from sqlalchemy.orm import Session
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.transaction_schema import TransactionCreate
from app.constants.vat import GCC_TAX_PROFILES
from app.services.audit_service import AuditService
from datetime import datetime
from typing import Optional

class TransactionService:
    @staticmethod
    def create_transaction(db: Session, transaction_data: TransactionCreate, user: User, business_id: Optional[int] = None):
        # Fallback to user's first business if not provided (e.g. in legacy tests)
        if not business_id:
            from app.models.business import Business, BusinessUser
            member = db.query(BusinessUser).filter(BusinessUser.user_id == user.id).first()
            if member:
                business_id = member.business_id
            else:
                # Create a default business on the fly
                first_biz = Business(
                    name=f"{user.username}'s Business",
                    owner_id=user.id,
                    industry=user.industry or "General",
                    country=user.country or "Oman",
                    currency=user.currency or "OMR",
                    vat_registered=user.vat_registered or False,
                    vat_number=user.vat_number,
                    starting_cash=user.starting_cash or 10000.0,
                    monthly_budget=user.monthly_budget or 0.0,
                    months_founded=1
                )
                db.add(first_biz)
                db.commit()
                db.refresh(first_biz)

                biz_user = BusinessUser(
                    business_id=first_biz.id,
                    user_id=user.id,
                    role="Owner"
                )
                db.add(biz_user)
                db.commit()
                business_id = first_biz.id

        # Determine country and currency based on the business
        from app.models.business import Business
        biz = db.query(Business).filter(Business.id == business_id).first()
        country = biz.country if biz else user.country

        # Fetch GCC profile parameters for the country
        tax_profile = GCC_TAX_PROFILES.get(country, {"rate": 0.05})
        vat_rate = tax_profile["rate"]

        vat_amount = 0.0
        if transaction_data.vat_applicable:
            # Formula: vat_amount = total_amount * (vat_rate / (1.0 + vat_rate))
            vat_amount = transaction_data.amount * (vat_rate / (1.0 + vat_rate))
            vat_amount = round(vat_amount, 3)

        db_transaction = Transaction(
            user_id=user.id,
            business_id=business_id,
            title=transaction_data.title,
            amount=transaction_data.amount,
            transaction_type=transaction_data.transaction_type,
            category=transaction_data.category,
            vat_applicable=transaction_data.vat_applicable,
            vat_amount=vat_amount,
            invoice_attached=transaction_data.invoice_attached,
            partner_name=transaction_data.partner_name,
            reference_number=transaction_data.reference_number,
            payment_method=transaction_data.payment_method,
            status=transaction_data.status,
            description=transaction_data.description,
            created_at=transaction_data.created_at or datetime.utcnow()
        )

        db.add(db_transaction)
        db.commit()
        db.refresh(db_transaction)

        # Run Audit Checks
        AuditService.audit_transaction(db, db_transaction, user)

        return db_transaction

    @staticmethod
    def get_transactions(db: Session, business_id: int, skip: int = 0, limit: int = 100):
        return db.query(Transaction).filter(
            Transaction.business_id == business_id
        ).order_by(Transaction.created_at.desc()).offset(skip).limit(limit).all()

    @staticmethod
    def delete_transaction(db: Session, transaction_id: int, business_id: int):
        transaction = db.query(Transaction).filter(
            Transaction.id == transaction_id,
            Transaction.business_id == business_id
        ).first()
        if transaction:
            AuditService.clear_audit_flags_for_transaction(db, transaction_id)
            db.delete(transaction)
            db.commit()
            return True
        return False