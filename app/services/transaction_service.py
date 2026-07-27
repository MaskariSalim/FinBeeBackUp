from sqlalchemy.orm import Session
import json
from app.models.transaction import Transaction
from app.models.transaction_audit_log import TransactionAuditLog
from app.models.user import User
from app.schemas.transaction_schema import TransactionCreate
from app.services.audit_service import AuditService
from app.services.tax_math import money_float, quantize_omr
from datetime import datetime
from typing import Optional

class TransactionService:
    @staticmethod
    def _snapshot(transaction: Transaction) -> str:
        return json.dumps({
            "id": transaction.id,
            "user_id": transaction.user_id,
            "business_id": transaction.business_id,
            "title": transaction.title,
            "amount": money_float(transaction.amount),
            "net_amount": money_float(transaction.net_amount),
            "transaction_type": transaction.transaction_type,
            "category": transaction.category,
            "invoice_attached": transaction.invoice_attached,
            "partner_name": transaction.partner_name,
            "reference_number": transaction.reference_number,
            "payment_method": transaction.payment_method,
            "status": transaction.status,
            "description": transaction.description,
            "created_at": transaction.created_at.isoformat() if transaction.created_at else None,
        }, sort_keys=True)

    @staticmethod
    def _write_transaction_log(db: Session, transaction: Transaction, user: User, action: str):
        db.add(TransactionAuditLog(
            transaction_id=transaction.id,
            business_id=transaction.business_id,
            user_id=user.id,
            action=action,
            snapshot_json=TransactionService._snapshot(transaction)
        ))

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
                    tax_registered=user.tax_registered or False,
                    tax_number=user.tax_number,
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
        else:
            from app.models.business import BusinessUser
            membership = db.query(BusinessUser).filter(
                BusinessUser.business_id == business_id,
                BusinessUser.user_id == user.id
            ).first()
            if not membership:
                raise ValueError("User is not a member of the target business.")

        requested_amount = quantize_omr(transaction_data.amount)
        net_amount = requested_amount

        db_transaction = Transaction(
            user_id=user.id,
            business_id=business_id,
            title=transaction_data.title,
            amount=requested_amount,
            net_amount=net_amount,
            transaction_type=transaction_data.transaction_type,
            category=transaction_data.category,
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

        TransactionService._write_transaction_log(db, db_transaction, user, "create")
        db.commit()

        # Run Audit Checks
        AuditService.audit_transaction(db, db_transaction, user)

        return db_transaction

    @staticmethod
    def get_transactions(db: Session, business_id: int, skip: int = 0, limit: int = 100):
        return db.query(Transaction).filter(
            Transaction.business_id == business_id
        ).order_by(Transaction.created_at.desc()).offset(skip).limit(limit).all()

    @staticmethod
    def delete_transaction(db: Session, transaction_id: int, business_id: int, user: Optional[User] = None):
        transaction = db.query(Transaction).filter(
            Transaction.id == transaction_id,
            Transaction.business_id == business_id
        ).first()
        if transaction:
            if user:
                TransactionService._write_transaction_log(db, transaction, user, "delete")
            AuditService.clear_audit_flags_for_transaction(db, transaction_id)
            db.delete(transaction)
            db.commit()
            return True
        return False

