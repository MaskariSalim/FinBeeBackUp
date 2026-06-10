from sqlalchemy.orm import Session
from sqlalchemy import func
from app.models.transaction import Transaction
from app.models.user import User
from app.models.business import Business
from app.schemas.transaction_schema import VatSummaryResponse
from app.constants.vat import GCC_TAX_PROFILES

class TaxService:
    @staticmethod
    def calculate_vat_summary(db: Session, business: Business) -> VatSummaryResponse:
        # Resolve User object to their active Business if passed (e.g. in legacy tests)
        from app.models.user import User
        if isinstance(business, User) or not hasattr(business, "months_founded"):
            from app.models.business import Business as BusinessModel, BusinessUser
            member = db.query(BusinessUser).filter(BusinessUser.user_id == business.id).first()
            if member:
                business = db.query(BusinessModel).filter(BusinessModel.id == member.business_id).first()

        # Load GCC profile
        profile = GCC_TAX_PROFILES.get(business.country, {
            "rate": 0.05,
            "threshold": 38500.0,
            "currency": "OMR"
        })
        vat_rate = profile["rate"]
        threshold_limit = profile["threshold"]
        currency = profile["currency"]

        # 1. Output VAT: VAT collected on sales (income)
        output_vat = db.query(func.sum(Transaction.vat_amount)).filter(
            Transaction.business_id == business.id,
            Transaction.transaction_type == "income",
            Transaction.vat_applicable == True
        ).scalar() or 0.0

        # 2. Input VAT: VAT paid on expenses/purchases/operational costs
        input_vat = db.query(func.sum(Transaction.vat_amount)).filter(
            Transaction.business_id == business.id,
            Transaction.transaction_type.in_(["expense", "purchase", "operational"]),
            Transaction.vat_applicable == True
        ).scalar() or 0.0

        # 3. Net VAT Payable = Output VAT - Input VAT
        net_vat_payable = output_vat - input_vat

        # 4. Check if the mandatory registration threshold is reached
        # Sum all taxable sales (income)
        total_taxable_turnover = db.query(func.sum(Transaction.amount)).filter(
            Transaction.business_id == business.id,
            Transaction.transaction_type == "income"
        ).scalar() or 0.0

        threshold_reached = total_taxable_turnover >= threshold_limit

        return VatSummaryResponse(
            input_vat=round(input_vat, 3),
            output_vat=round(output_vat, 3),
            net_vat_payable=round(net_vat_payable, 3),
            vat_rate=vat_rate,
            threshold_reached=threshold_reached,
            threshold_limit=threshold_limit,
            currency=currency
        )