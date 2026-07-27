from sqlalchemy import Column, Integer, String, Boolean, Float, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from datetime import datetime, timezone
from app.database.connection import Base

class Business(Base):
    __tablename__ = "businesses"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True, nullable=False)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    industry = Column(String, nullable=True)
    country = Column(String, nullable=False)  # Oman, KSA, UAE, etc.
    currency = Column(String, nullable=False)  # OMR, SAR, AED, etc.
    tax_registered = Column(Boolean, default=False)
    tax_number = Column(String, nullable=True)
    starting_cash = Column(Float, default=10000.0)
    monthly_budget = Column(Float, default=0.0)
    months_founded = Column(Integer, default=1)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    # Relationships
    owner = relationship("User", backref="owned_businesses")

class BusinessUser(Base):
    __tablename__ = "business_users"
    __table_args__ = (
        UniqueConstraint("business_id", "user_id", name="uq_business_user_membership"),
    )

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(Integer, ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role = Column(String, nullable=False, default="Owner")  # Owner, Accountant, Auditor, Staff
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    # Relationships
    business = relationship("Business", backref="member_users")
    user = relationship("User", backref="business_memberships")


class BusinessTaxProfile(Base):
    __tablename__ = "business_tax_profiles"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(Integer, ForeignKey("businesses.id", ondelete="CASCADE"), unique=True, nullable=False)
    
    # Oman specific
    share_capital = Column(Float, default=0.0)
    employee_headcount = Column(Integer, default=0)
    is_restricted_category = Column(Boolean, default=False)
    riyada_registered = Column(Boolean, default=False)
    
    # Common financial statement fields
    tax_deductions = Column(Float, default=0.0)
    depreciation_amortization = Column(Float, default=0.0)
    current_assets = Column(Float, default=0.0)
    current_liabilities = Column(Float, default=0.0)
    inventory = Column(Float, default=0.0)
    operating_cash_flow = Column(Float, default=0.0)
    
    # UAE specific
    is_free_zone = Column(Boolean, default=False)
    has_economic_substance = Column(Boolean, default=False)
    only_qualifying_activities = Column(Boolean, default=False)
    passes_de_minimis = Column(Boolean, default=False)
    elects_sbr = Column(Boolean, default=False)
    
    # Saudi specific
    saudi_gcc_ownership_pct = Column(Float, default=100.0)
    is_rhq = Column(Boolean, default=False)
    provisions = Column(Float, default=0.0)
    
    # Bahrain specific
    is_multinational_pillar2 = Column(Boolean, default=False)
    
    # Generic/Qatar/Kuwait foreign CIT ownership splits
    foreign_ownership_pct = Column(Float, default=0.0)

    # Relationships
    business = relationship("Business", backref="tax_profile")
