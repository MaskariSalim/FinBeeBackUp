from sqlalchemy.orm import Session
from sqlalchemy import func
from app.models.transaction import Transaction
from app.models.business import Business
from datetime import datetime, timedelta
from app.services.tax_math import money_float, quantize_omr, to_decimal

class ForecastService:
    @staticmethod
    def generate_forecast(
        db: Session,
        business: Business,
        months_to_project: int = 12,
        staff_change: float = 0.0,
        rent_pct: float = 0.0,
        revenue_growth_pct: float = 0.0,
        marketing_change: float = 0.0
    ) -> dict:
        """
        Runs cash flow forecasting for a business over M months.
        Factors in current cash, average historical values, and what-if inputs.
        """
        # 1. Fetch historical income & expenses
        transactions = db.query(Transaction).filter(
            Transaction.business_id == business.id
        ).all()

        # Compute current cash position
        total_income = quantize_omr(sum(to_decimal(t.amount) for t in transactions if t.transaction_type == "income"))
        total_expense = quantize_omr(sum(to_decimal(t.amount) for t in transactions if t.transaction_type in ["expense", "purchase", "operational"]))
        net_profit = total_income - total_expense
        current_cash = quantize_omr(to_decimal(business.starting_cash) + net_profit)

        # Calculate historical monthly averages
        # Find time delta in months
        oldest_tx = db.query(func.min(Transaction.created_at)).filter(
            Transaction.business_id == business.id
        ).scalar()

        months_diff = 1
        if oldest_tx:
            days = (datetime.utcnow() - oldest_tx).days
            months_diff = max(1, int(days / 30))

        # Averages
        avg_monthly_rev = total_income / months_diff
        avg_monthly_exp = total_expense / months_diff

        # Fallbacks for new businesses
        if avg_monthly_rev == 0:
            avg_monthly_rev = to_decimal("3000.000")  # Reasonable starter baseline
        if avg_monthly_exp == 0:
            avg_monthly_exp = to_decimal("1500.000")

        # 2. Apply "What-If" Scenario Adjustments
        # Revenue Growth
        adjusted_rev = avg_monthly_rev * (to_decimal("1.0") + (to_decimal(revenue_growth_pct) / to_decimal("100.0")))
        
        # Expense adjustments: Rent change, staff change, marketing change
        # Rent is typically ~20% of expenses for average SMEs, let's assume rent_pct applies to that portion,
        # or apply it as a scaling factor on opex.
        base_opex_adjusted = avg_monthly_exp * (to_decimal("1.0") + (to_decimal(rent_pct) / to_decimal("100.0")) * to_decimal("0.25"))  # Rent is assumed 25% of opex
        adjusted_exp = base_opex_adjusted + to_decimal(staff_change) + to_decimal(marketing_change)

        monthly_net = adjusted_rev - adjusted_exp

        # 3. Build Projections
        monthly_data = []
        running_cash = current_cash
        shortfall_projected = False
        shortfall_month = -1

        # Add initial month
        monthly_data.append({
            "month": "Now",
            "cash": money_float(running_cash),
            "revenue": money_float(avg_monthly_rev),
            "expenses": money_float(avg_monthly_exp)
        })

        for i in range(1, months_to_project + 1):
            running_cash += monthly_net
            if running_cash < 0:
                shortfall_projected = True
                if shortfall_month == -1:
                    shortfall_month = i
                running_cash = to_decimal("0.000")  # Cash cannot be negative in physical account

            # Generate month label: M+1, M+2...
            monthly_data.append({
                "month": f"M+{i}",
                "cash": money_float(running_cash),
                "revenue": money_float(adjusted_rev),
                "expenses": money_float(adjusted_exp)
            })

        # Calculate Runway
        projected_runway = to_decimal("999.0")
        if adjusted_exp > 0:
            projected_runway = current_cash / adjusted_exp
            if projected_runway < 0:
                projected_runway = to_decimal("0.0")

        # Calculate Survival Score (out of 100)
        # Based on runway and cash shortfall
        survival_score = 100
        if shortfall_projected:
            # Shortfall within projection window
            survival_score = max(10, int((shortfall_month / months_to_project) * 80))
        elif projected_runway < to_decimal("3"):
            survival_score = 40
        elif projected_runway < to_decimal("6"):
            survival_score = 70
        else:
            survival_score = 95

        return {
            "current_cash": money_float(current_cash),
            "projected_burn_rate": money_float(adjusted_exp),
            "projected_revenue": money_float(adjusted_rev),
            "projected_runway": round(float(projected_runway), 1),
            "shortfall_projected": shortfall_projected,
            "shortfall_month": shortfall_month,
            "survival_score": survival_score,
            "monthly_projections": monthly_data,
            "currency": business.currency
        }
