from sqlalchemy.orm import Session
from sqlalchemy import func
from app.models.transaction import Transaction
from app.models.user import User
from app.models.business import Business
from app.schemas.transaction_schema import TaxSummaryResponse
from app.services.tax_math import CORPORATE_TAX_RATE, corporate_tax_payable, money_float, quantize_omr

class TaxService:
    @staticmethod
    def _apply_period(query, start_date=None, end_date=None):
        if start_date:
            query = query.filter(Transaction.created_at >= start_date)
        if end_date:
            query = query.filter(Transaction.created_at <= end_date)
        return query

    @staticmethod
    def calculate_tax_summary(db: Session, business: Business, start_date=None, end_date=None) -> TaxSummaryResponse:
        # Resolve User object to their active Business if passed (e.g. in legacy tests)
        from app.models.user import User
        if isinstance(business, User) or not hasattr(business, "months_founded"):
            from app.models.business import Business as BusinessModel, BusinessUser
            member = db.query(BusinessUser).filter(BusinessUser.user_id == business.id).first()
            if member:
                business = db.query(BusinessModel).filter(BusinessModel.id == member.business_id).first()

        income_query = db.query(func.sum(Transaction.amount)).filter(
            Transaction.business_id == business.id,
            Transaction.transaction_type == "income"
        )
        total_income = quantize_omr(TaxService._apply_period(income_query, start_date, end_date).scalar() or 0.0)

        expense_query = db.query(func.sum(Transaction.amount)).filter(
            Transaction.business_id == business.id,
            Transaction.transaction_type.in_(["expense", "purchase", "operational"])
        )
        total_expenses = quantize_omr(TaxService._apply_period(expense_query, start_date, end_date).scalar() or 0.0)

        profit = quantize_omr(total_income - total_expenses)
        tax_payable = corporate_tax_payable(profit)
        profit_after_tax = quantize_omr(profit - tax_payable)

        return TaxSummaryResponse(
            gross_revenue=money_float(total_income),
            total_expenses=money_float(total_expenses),
            profit=money_float(profit),
            tax_payable=money_float(tax_payable),
            profit_after_tax=money_float(profit_after_tax),
            tax_rate=float(CORPORATE_TAX_RATE),
            currency=business.currency
        )

