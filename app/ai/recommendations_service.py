from sqlalchemy.orm import Session
from sqlalchemy import func
from app.models.transaction import Transaction
from app.models.business import Business
from app.ai.anomaly_service import AnomalyService
from app.constants.vat import GCC_TAX_PROFILES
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
        total_income = sum(t.amount for t in transactions if t.transaction_type == "income")
        total_expense = sum(t.amount for t in transactions if t.transaction_type in ["expense", "purchase", "operational"])
        current_cash = business.starting_cash + (total_income - total_expense)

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
            if runway < 3.0:
                recommendations.append({
                    "title": "Critical Cash Runway Alert",
                    "type": "danger",
                    "message": f"Your runway is estimated at {round(runway, 1)} months based on a burn rate of {round(monthly_burn, 2)} {cur}/mo. Explore the Forecasting tool to model cost-reduction scenarios."
                })
            elif runway < 6.0:
                recommendations.append({
                    "title": "Moderate Cash Runway Warning",
                    "type": "warning",
                    "message": f"Cash runway is currently {round(runway, 1)} months. Consider optimizing operating expenditures."
                })
        else:
            runway = 999.0

        # 2. Reclaimable VAT Optimization
        # Find expenses where VAT was not applied, but the category usually contains reclaimable VAT
        reclaimable_categories = ["Rent & Utilities", "Technology & Software", "Marketing & Sales", "COGS"]
        unreclaimed_amount = sum(
            t.amount for t in transactions 
            if t.category in reclaimable_categories 
            and t.transaction_type in ["expense", "purchase", "operational"]
            and not t.vat_applicable
        )

        tax_profile = GCC_TAX_PROFILES.get(business.country, {"rate": 0.05})
        vat_rate = tax_profile["rate"]

        if unreclaimed_amount > 100.0:
            potential_saving = unreclaimed_amount * (vat_rate / (1.0 + vat_rate))
            recommendations.append({
                "title": "Reclaimable VAT Opportunity",
                "type": "success",
                "message": f"You recorded {round(unreclaimed_amount, 2)} {cur} of utility, software, or marketing costs without VAT. If you hold valid tax invoices, you could reclaim up to {round(potential_saving, 3)} {cur} in your next VAT return."
            })

        # 3. Anomaly Feed Integration
        anomalies = AnomalyService.detect_anomalies(db, business.id)
        for anomaly in anomalies[:3]:  # Push top 3 warnings
            recommendations.append({
                "title": f"Risk Detected: {anomaly['warning_type'].replace('_', ' ').title()}",
                "type": "warning" if anomaly["warning_type"] in ["outlier_detected", "manipulated_pattern"] else "danger",
                "message": anomaly["message"]
            })

        # 4. VAT Registration Threshold Alert
        threshold = tax_profile.get("threshold", 38500.0)
        # Sum taxable income (all income)
        taxable_sales = total_income
        pct = (taxable_sales / threshold) * 100
        
        if pct >= 100.0:
            recommendations.append({
                "title": "Action Required: VAT Registration",
                "type": "danger",
                "message": f"Your annual sales of {round(taxable_sales, 2)} {cur} exceed the mandatory VAT threshold of {round(threshold, 2)} {cur}. You are required by local tax law to register for VAT immediately."
            })
        elif pct >= 80.0:
            recommendations.append({
                "title": "Impending VAT Registration Threshold",
                "type": "warning",
                "message": f"Your sales have reached {round(pct, 1)}% of the mandatory VAT registration limit ({round(threshold, 2)} {cur}). Prepare your books and monitor sales closely."
            })

        # 5. Generic Advisory Fallbacks
        if len(recommendations) == 0:
            recommendations.append({
                "title": "Financial Health Stable",
                "type": "success",
                "message": "Your cash flow is positive, transactions are clean, and no anomalies or tax warning thresholds have been triggered. Keep recording records to maintain insight precision!"
            })

        return recommendations