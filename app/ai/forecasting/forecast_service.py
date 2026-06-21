from sqlalchemy.orm import Session
from sqlalchemy import func
from app.models.transaction import Transaction
from app.models.business import Business
from datetime import datetime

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
        transactions = db.query(Transaction).filter(
            Transaction.business_id == business.id
        ).all()

        total_income = sum(t.amount for t in transactions if t.transaction_type == "income")
        total_expense = sum(t.amount for t in transactions if t.transaction_type in ["expense", "purchase", "operational"])
        net_profit = total_income - total_expense
        current_cash = business.starting_cash + net_profit

        oldest_tx = db.query(func.min(Transaction.created_at)).filter(
            Transaction.business_id == business.id
        ).scalar()

        months_diff = 1
        if oldest_tx:
            days = (datetime.utcnow() - oldest_tx).days
            months_diff = max(1, int(days / 30))

        avg_monthly_rev = total_income / months_diff
        avg_monthly_exp = total_expense / months_diff

        if avg_monthly_rev == 0:
            avg_monthly_rev = 3000.0
        if avg_monthly_exp == 0:
            avg_monthly_exp = 1500.0

        adjusted_rev = avg_monthly_rev * (1.0 + (revenue_growth_pct / 100.0))
        base_opex_adjusted = avg_monthly_exp * (1.0 + (rent_pct / 100.0) * 0.25)
        adjusted_exp = base_opex_adjusted + staff_change + marketing_change

        monthly_net = adjusted_rev - adjusted_exp

        monthly_data = []
        running_cash = current_cash
        shortfall_projected = False
        shortfall_month = -1

        monthly_data.append({
            "month": "Now",
            "cash": round(running_cash, 3),
            "revenue": round(avg_monthly_rev, 3),
            "expenses": round(avg_monthly_exp, 3)
        })

        for i in range(1, months_to_project + 1):
            running_cash += monthly_net
            if running_cash < 0:
                shortfall_projected = True
                if shortfall_month == -1:
                    shortfall_month = i
                running_cash = 0.0

            monthly_data.append({
                "month": f"M+{i}",
                "cash": round(running_cash, 3),
                "revenue": round(adjusted_rev, 3),
                "expenses": round(adjusted_exp, 3)
            })

        projected_runway = 999.0
        if adjusted_exp > 0:
            projected_runway = current_cash / adjusted_exp
            if projected_runway < 0:
                projected_runway = 0.0

        survival_score = 100
        if shortfall_projected:
            survival_score = max(10, int((shortfall_month / months_to_project) * 80))
        elif projected_runway < 3:
            survival_score = 40
        elif projected_runway < 6:
            survival_score = 70
        else:
            survival_score = 95

        return {
            "current_cash": round(current_cash, 3),
            "projected_burn_rate": round(adjusted_exp, 3),
            "projected_revenue": round(adjusted_rev, 3),
            "projected_runway": round(projected_runway, 1),
            "shortfall_projected": shortfall_projected,
            "shortfall_month": shortfall_month,
            "survival_score": survival_score,
            "monthly_projections": monthly_data,
            "currency": business.currency
        }