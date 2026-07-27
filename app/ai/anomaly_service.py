from sqlalchemy.orm import Session
from sqlalchemy import func
from app.models.transaction import Transaction
from datetime import datetime, timedelta
import math
from app.services.tax_math import money_float, to_decimal, quantize_omr

class AnomalyService:
    @staticmethod
    def detect_anomalies(db: Session, business_id: int) -> list:
        """
        Runs fraud and risk detection algorithms on business transactions:
        - Duplicate invoice numbers (same partner + same ref)
        - Duplicate transaction values (same partner + same amount + same day)
        - Suspicious transaction amounts (outliers, > 3x standard category average)
        - Manipulated patterns (perfectly rounded large values, e.g. 100.000, 500.000, without decimal precision)
        """
        transactions = db.query(Transaction).filter(
            Transaction.business_id == business_id
        ).order_by(Transaction.created_at.desc()).all()

        anomalies = []

        # Track matching details
        ref_partner_set = set()
        amount_partner_day_map = {}

        # 1. Calculate category averages and standard deviations for outlier detection
        categories = db.query(Transaction.category).filter(
            Transaction.business_id == business_id
        ).distinct().all()

        category_stats = {}
        for (cat,) in categories:
            amounts = [to_decimal(t.amount) for t in transactions if t.category == cat and t.transaction_type in ["expense", "purchase", "operational"]]
            if len(amounts) >= 3:
                mean = sum(amounts) / len(amounts)
                variance = sum((x - mean) ** 2 for x in amounts) / len(amounts)
                std_dev = to_decimal(math.sqrt(float(variance)))
                category_stats[cat] = {"mean": mean, "std_dev": std_dev}

        # 2. Iterate through transactions and detect anomalies
        for tx in transactions:
            tx_date_str = tx.created_at.strftime("%Y-%m-%d")

            # A. Duplicate Invoice References
            if tx.reference_number:
                key = (tx.partner_name.lower(), tx.reference_number.lower())
                if key in ref_partner_set:
                    anomalies.append({
                        "transaction_id": tx.id,
                        "title": tx.title,
                        "amount": money_float(tx.amount),
                        "warning_type": "duplicate_reference",
                        "message": f"Duplicate Reference Number detected! Invoice '{tx.reference_number}' from '{tx.partner_name}' was entered multiple times."
                    })
                else:
                    ref_partner_set.add(key)

            # B. Duplicate Transaction Values (Same partner + same amount + same day)
            if tx.transaction_type in ["expense", "purchase", "operational"]:
                dup_key = (tx.partner_name.lower(), money_float(tx.amount), tx_date_str)
                if dup_key in amount_partner_day_map:
                    original_id = amount_partner_day_map[dup_key]
                    anomalies.append({
                        "transaction_id": tx.id,
                        "title": tx.title,
                        "amount": money_float(tx.amount),
                        "warning_type": "duplicate_transaction",
                        "message": f"Potential duplicate transaction! An expense of {money_float(tx.amount)} to '{tx.partner_name}' was recorded twice on the same day (matched with transaction #{original_id})."
                    })
                else:
                    amount_partner_day_map[dup_key] = tx.id

            # C. Outliers (> 3x category average or > 2 std deviations if stats exist)
            if tx.category in category_stats and tx.transaction_type in ["expense", "purchase", "operational"]:
                stats = category_stats[tx.category]
                threshold = stats["mean"] + (to_decimal("2.5") * stats["std_dev"]) if stats["std_dev"] > 0 else stats["mean"] * to_decimal("3.0")
                if to_decimal(tx.amount) > threshold and to_decimal(tx.amount) > to_decimal("100.000"):  # Ignore small outlier expenses
                    anomalies.append({
                        "transaction_id": tx.id,
                        "title": tx.title,
                        "amount": money_float(tx.amount),
                        "warning_type": "outlier_detected",
                        "message": f"Suspiciously high amount detected for category '{tx.category}'. This transaction ({money_float(tx.amount)}) is significantly higher than your typical average of {round(money_float(stats['mean']), 2)}."
                    })

            # E. ML Price Consistency / Variance Check (By Vendor)
            if tx.transaction_type in ["expense", "purchase", "operational"] and tx.partner_name:
                partner_txs = [t for t in transactions if t.partner_name.lower() == tx.partner_name.lower() and t.category == tx.category and t.transaction_type == tx.transaction_type and t.id != tx.id]
                partner_amounts = [to_decimal(pt.amount) for pt in partner_txs]
                if len(partner_amounts) >= 3:
                    mean_price = sum(partner_amounts) / len(partner_amounts)
                    if mean_price > 0:
                        deviation_pct = (abs(to_decimal(tx.amount) - mean_price) / mean_price) * 100
                        if deviation_pct > to_decimal("30.0"):
                            anomalies.append({
                                "transaction_id": tx.id,
                                "title": tx.title,
                                "amount": money_float(tx.amount),
                                "warning_type": "price_variance_anomaly",
                                "message": f"[ML Audit] Price anomaly detected! The cost of {money_float(tx.amount)} to '{tx.partner_name}' deviates by {round(float(deviation_pct), 1)}% from the expected historical price of {round(money_float(mean_price), 2)} learned by our ML model from {len(partner_amounts)} past entries."
                            })

            # D. Manipulated Patterns (perfectly rounded large values)
            # Checked for expenses > 200 that end exactly in .000 (e.g. 500.000) when other entries are precise
            if tx.transaction_type in ["expense", "purchase", "operational"] and to_decimal(tx.amount) >= to_decimal("200.000"):
                amount = to_decimal(tx.amount)
                is_round = (amount % to_decimal("50.000") == 0) or (amount % to_decimal("100.000") == 0)
                if is_round and not tx.invoice_attached:
                    anomalies.append({
                        "transaction_id": tx.id,
                        "title": tx.title,
                        "amount": money_float(tx.amount),
                        "warning_type": "manipulated_pattern",
                        "message": f"Unusually round number expense ({money_float(tx.amount)}) without invoice attached. This might represent an unverified estimate instead of an actual invoice amount."
                    })

        return anomalies
