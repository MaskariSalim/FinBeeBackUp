from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from datetime import datetime
from app.database.connection import Base

class AuditFlag(Base):
    __tablename__ = "audit_flags"

    id = Column(Integer, primary_key=True, index=True)
    transaction_id = Column(Integer, ForeignKey("transactions.id"), nullable=False)
    warning_type = Column(String, index=True, nullable=False)  # missing_invoice, abnormal_spending, category_validation
    message = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    transaction = relationship("Transaction", backref="audit_flags")
