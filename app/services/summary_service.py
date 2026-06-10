from sqlalchemy.orm import Session
from sqlalchemy import func
from app.models.transaction import Transaction
from app.models.user import User
from app.models.business import Business
from app.schemas.transaction_schema import FinancialSummaryResponse, ExpenseBreakdown, CashFlowMetrics
from datetime import datetime

class SummaryService:
    @staticmethod
    def calculate_summary(db: Session, business: Business) -> FinancialSummaryResponse:
        # Resolve User object to their active Business if passed (e.g. in legacy tests)
        from app.models.user import User
        if isinstance(business, User) or not hasattr(business, "months_founded"):
            from app.models.business import Business as BusinessModel, BusinessUser
            member = db.query(BusinessUser).filter(BusinessUser.user_id == business.id).first()
            if member:
                business = db.query(BusinessModel).filter(BusinessModel.id == member.business_id).first()

        # 1. Gross Revenue (sum of income transactions for this business)
        gross_revenue = db.query(func.sum(Transaction.amount)).filter(
            Transaction.business_id == business.id,
            Transaction.transaction_type == "income"
        ).scalar() or 0.0

        # 2. COGS (sum of purchase transactions or transactions in COGS category)
        cogs = db.query(func.sum(Transaction.amount)).filter(
            Transaction.business_id == business.id,
            (Transaction.transaction_type == "purchase") | (Transaction.category == "COGS")
        ).scalar() or 0.0

        # 3. Operating Expenses (sum of expense/operational transactions, excluding COGS)
        operating_expenses = db.query(func.sum(Transaction.amount)).filter(
            Transaction.business_id == business.id,
            (Transaction.transaction_type.in_(["expense", "operational"])) &
            (Transaction.category != "COGS")
        ).scalar() or 0.0

        # 4. Net Profit & Profit Margin
        net_profit = gross_revenue - (cogs + operating_expenses)
        profit_margin = 0.0
        if gross_revenue > 0:
            profit_margin = (net_profit / gross_revenue) * 100.0

        # 5. Cash Position (Business-defined starting balance + Net Profit)
        cash_position = business.starting_cash + net_profit

        # 6. Burn Rate (average monthly spending)
        oldest_expense = db.query(func.min(Transaction.created_at)).filter(
            Transaction.business_id == business.id,
            Transaction.transaction_type.in_(["expense", "purchase", "operational"])
        ).scalar()

        total_expenses = cogs + operating_expenses
        burn_rate = 0.0

        if total_expenses > 0:
            if oldest_expense:
                days_diff = (datetime.utcnow() - oldest_expense).days
                if days_diff < 1:
                    days_diff = 1  # prevent division by zero
                # Calculate monthly equivalent (30 days)
                burn_rate = (total_expenses / days_diff) * 30.0
            else:
                burn_rate = total_expenses  # Default fallback if no dates

        # 7. Runway (Cash Position / Burn Rate)
        runway = 999.0  # Represents infinite runway
        if burn_rate > 0:
            runway = cash_position / burn_rate
            if runway < 0:
                runway = 0.0

        # Round values to 3 decimal places (standard for GCC)
        return FinancialSummaryResponse(
            gross_revenue=round(gross_revenue, 3),
            net_profit=round(net_profit, 3),
            profit_margin=round(profit_margin, 2),
            expense_breakdown=ExpenseBreakdown(
                cogs=round(cogs, 3),
                operating_expenses=round(operating_expenses, 3)
            ),
            cash_flow=CashFlowMetrics(
                cash_position=round(cash_position, 3),
                burn_rate=round(burn_rate, 3),
                runway=round(runway, 1)
            ),
            currency=business.currency
        )