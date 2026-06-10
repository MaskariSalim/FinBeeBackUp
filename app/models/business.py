from sqlalchemy import Column, Integer, String, Boolean, Float, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from datetime import datetime
from app.database.connection import Base

class Business(Base):
    __tablename__ = "businesses"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True, nullable=False)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    industry = Column(String, nullable=True)
    country = Column(String, nullable=False)  # Oman, KSA, UAE, etc.
    currency = Column(String, nullable=False)  # OMR, SAR, AED, etc.
    vat_registered = Column(Boolean, default=False)
    vat_number = Column(String, nullable=True)
    starting_cash = Column(Float, default=10000.0)
    monthly_budget = Column(Float, default=0.0)
    months_founded = Column(Integer, default=1)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    owner = relationship("User", backref="owned_businesses")

class BusinessUser(Base):
    __tablename__ = "business_users"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(Integer, ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role = Column(String, nullable=False, default="Owner")  # Owner, Accountant, Auditor, Staff
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    business = relationship("Business", backref="member_users")
    user = relationship("User", backref="business_memberships")