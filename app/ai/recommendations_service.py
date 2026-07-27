from sqlalchemy.orm import Session
from sqlalchemy import func
from app.models.transaction import Transaction
from app.models.business import Business
from app.ai.anomaly_service import AnomalyService
from app.services.tax_math import corporate_tax_payable, money_float, quantize_omr, to_decimal
from datetime import datetime, timedelta

class RecommendationsService:
    @staticmethod
    def generate_recommendations(db: Session, business: Business) -> list:
        """
        Analyzes business records to produce real-time financial intelligence feed.
        """
        transactions = db.query(Transaction).filter(
            Transaction.business_id == business.id
        ).all()

        recommendations = []
        cur = business.currency

        # Calculate basic metrics
        total_income = quantize_omr(sum(to_decimal(t.amount) for t in transactions if t.transaction_type == "income"))
        total_expense = quantize_omr(sum(to_decimal(t.amount) for t in transactions if t.transaction_type in ["expense", "purchase", "operational"]))
        current_cash = quantize_omr(to_decimal(business.starting_cash) + (total_income - total_expense))

        # 1. Runway Warning
        # Calculate monthly opex
        oldest_tx = db.query(func.min(Transaction.created_at)).filter(
            Transaction.business_id == business.id
        ).scalar()
        
        months_diff = 1
        if oldest_tx:
            days = (datetime.utcnow() - oldest_tx).days
            months_diff = max(1, int(days / 30))
        
        monthly_burn = total_expense / months_diff
        
        if monthly_burn > 0:
            runway = current_cash / monthly_burn
            if runway < to_decimal("3.0"):
                recommendations.append({
                    "title": "Critical Cash Runway Alert",
                    "type": "danger",
                    "message": f"Your runway is estimated at {round(float(runway), 1)} months based on a burn rate of {round(money_float(monthly_burn), 2)} {cur}/mo. Explore the Forecasting tool to model cost-reduction scenarios."
                })
            elif runway < to_decimal("6.0"):
                recommendations.append({
                    "title": "Moderate Cash Runway Warning",
                    "type": "warning",
                    "message": f"Cash runway is currently {round(float(runway), 1)} months. Consider optimizing operating expenditures."
                })
        else:
            runway = 999.0

        profit = quantize_omr(total_income - total_expense)
        tax_payable = corporate_tax_payable(profit)
        if tax_payable > to_decimal("0.000"):
            recommendations.append({
                "title": "Corporate Tax Estimate",
                "type": "warning",
                "message": f"Based on current profit of {money_float(profit)} {cur}, estimated tax payable at 5% is {money_float(tax_payable)} {cur}."
            })

        # 3. Anomaly Feed Integration
        anomalies = AnomalyService.detect_anomalies(db, business.id)
        for anomaly in anomalies[:3]:  # Push top 3 warnings
            recommendations.append({
                "title": f"Risk Detected: {anomaly['warning_type'].replace('_', ' ').title()}",
                "type": "warning" if anomaly["warning_type"] in ["outlier_detected", "manipulated_pattern"] else "danger",
                "message": anomaly["message"]
            })

        # 5. Generic Advisory Fallbacks
        if len(recommendations) == 0:
            recommendations.append({
                "title": "Financial Health Stable",
                "type": "success",
                "message": "Your cash flow is positive, transactions are clean, and no anomalies or tax warning thresholds have been triggered. Keep recording records to maintain insight precision!"
            })

        return recommendations
