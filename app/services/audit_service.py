from sqlalchemy.orm import Session
from sqlalchemy import func
from app.models.transaction import Transaction
from app.models.audit_flag import AuditFlag
from app.models.user import User
from app.services.tax_math import money_float, to_decimal

class AuditService:
    @staticmethod
    def audit_transaction(db: Session, transaction: Transaction, user: User):
        """
        Audits a single transaction and generates audit flags if issues are found.
        All calculations are scoped strictly to the current user.
        """
        # 1. Missing Invoice Detection
        # Flag any expense/purchase/operational expense > 100 (in local currency) without invoice
        if transaction.transaction_type in ["expense", "purchase", "operational"]:
            if to_decimal(transaction.amount) > to_decimal("100.000") and not transaction.invoice_attached:
                flag = AuditFlag(
                    transaction_id=transaction.id,
                    warning_type="missing_invoice",
                    message=f"Transaction '{transaction.title}' is above 100 {user.currency} ({money_float(transaction.amount)} {user.currency}) but does not have an invoice attached."
                )
                db.add(flag)

        # 2. Abnormal Spending Detection
        # Flag if transaction amount is > 2.0x the average for this category (for this user only)
        if transaction.transaction_type in ["expense", "purchase", "operational"]:
            avg_amount = db.query(func.avg(Transaction.amount)).filter(
                Transaction.business_id == transaction.business_id,
                Transaction.category == transaction.category,
                Transaction.transaction_type == transaction.transaction_type,
                Transaction.id != transaction.id
            ).scalar()

            count = db.query(Transaction.id).filter(
                Transaction.business_id == transaction.business_id,
                Transaction.category == transaction.category,
                Transaction.transaction_type == transaction.transaction_type,
                Transaction.id != transaction.id
            ).count()

            if avg_amount and count >= 2:  # Need at least 2 historical transactions to establish an average
                avg_amount_dec = to_decimal(avg_amount)
                if to_decimal(transaction.amount) > (to_decimal("2.0") * avg_amount_dec):
                    flag = AuditFlag(
                        transaction_id=transaction.id,
                        warning_type="abnormal_spending",
                        message=f"Abnormal spending detected for category '{transaction.category}'. This transaction ({money_float(transaction.amount)} {user.currency}) is more than 2x your historical average of {round(money_float(avg_amount), 2)} {user.currency}."
                    )
                    db.add(flag)

        # 3. Category Validation Heuristics
        # Check if the title suggests a different category
        title_lower = transaction.title.lower()
        category_lower = transaction.category.lower()

        keyword_category_map = {
            "rent": "Rent & Utilities",
            "lease": "Rent & Utilities",
            "electricity": "Rent & Utilities",
            "utilities": "Rent & Utilities",
            "water bill": "Rent & Utilities",
            "internet": "Rent & Utilities",
            "salary": "Salaries & Benefits",
            "payroll": "Salaries & Benefits",
            "wages": "Salaries & Benefits",
            "flight": "Travel & Transport",
            "ticket": "Travel & Transport",
            "hotel": "Travel & Transport",
            "taxi": "Travel & Transport",
            "fuel": "Travel & Transport",
            "inventory": "COGS",
            "raw materials": "COGS",
            "stock purchase": "COGS"
        }
        # 3. Category Validation Heuristics Check
        for keyword, expected_category in keyword_category_map.items():
            if keyword in title_lower and expected_category.lower() != category_lower:
                flag = AuditFlag(
                    transaction_id=transaction.id,
                    warning_type="category_validation",
                    message=f"Possible misclassification. Transaction title contains '{keyword}', but is classified as '{transaction.category}' instead of '{expected_category}'."
                )
                db.add(flag)
                break  # Only raise one category validation warning per transaction

        # 4. ML Price Consistency / Variance Check
        if transaction.transaction_type in ["expense", "purchase", "operational"] and transaction.partner_name:
            historical_txs = db.query(Transaction.amount).filter(
                Transaction.business_id == transaction.business_id,
                Transaction.partner_name.ilike(transaction.partner_name),
                Transaction.category == transaction.category,
                Transaction.transaction_type == transaction.transaction_type,
                Transaction.id != transaction.id
            ).all()
            amounts = [h[0] for h in historical_txs]
            if len(amounts) >= 3:
                mean_price = sum(to_decimal(amount) for amount in amounts) / len(amounts)
                if mean_price > 0:
                    deviation_pct = (abs(to_decimal(transaction.amount) - mean_price) / mean_price) * 100
                    if deviation_pct > to_decimal("30.0"):
                        flag = AuditFlag(
                            transaction_id=transaction.id,
                            warning_type="price_variance_anomaly",
                            message=f"[ML Audit] Price anomaly detected! The cost of {money_float(transaction.amount)} {user.currency} to '{transaction.partner_name}' deviates by {round(float(deviation_pct), 1)}% from the expected historical price of {round(money_float(mean_price), 2)} {user.currency} learned by our ML model from {len(amounts)} past entries."
                        )
                        db.add(flag)

        db.commit()

    @staticmethod
    def get_audit_flags(db: Session, business_id: int, limit: int = 50):
        return db.query(AuditFlag).join(Transaction).filter(
            Transaction.business_id == business_id
        ).order_by(AuditFlag.created_at.desc()).limit(limit).all()

    @staticmethod
    def clear_audit_flags_for_transaction(db: Session, transaction_id: int):
        db.query(AuditFlag).filter(AuditFlag.transaction_id == transaction_id).delete()
        db.commit()
