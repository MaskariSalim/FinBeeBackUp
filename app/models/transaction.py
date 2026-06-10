from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from datetime import datetime
from app.database.connection import Base

class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    business_id = Column(Integer, ForeignKey("businesses.id", ondelete="CASCADE"), nullable=True)
    title = Column(String, index=True, nullable=False)
    amount = Column(Float, nullable=False)  # Total amount (inclusive of local VAT)
    transaction_type = Column(String, index=True, nullable=False)  # income, expense, purchase, operational
    category = Column(String, index=True, nullable=False)
    vat_applicable = Column(Boolean, default=False)
    vat_amount = Column(Float, default=0.0)
    invoice_attached = Column(Boolean, default=False)
    
    # Detailed Accounting Fields
    partner_name = Column(String, nullable=False)  # e.g., Omantel, Oman Air, Client ABC
    reference_number = Column(String, nullable=True)  # e.g., INV-2026-004
    payment_method = Column(String, default="Bank Transfer")  # Bank Transfer, Card, Cash
    status = Column(String, default="Paid")  # Paid, Pending, Refunded
    description = Column(String, nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow)

    business = relationship("Business", backref="transactions")