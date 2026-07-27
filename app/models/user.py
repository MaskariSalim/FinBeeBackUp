from sqlalchemy import Column, Integer, String, Boolean, Float, DateTime
from datetime import datetime
from app.database.connection import Base

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    
    # GCC Profile Configurations
    country = Column(String, nullable=False)  # Oman, KSA, UAE, Bahrain, Qatar, Kuwait
    currency = Column(String, nullable=False)  # OMR, SAR, AED, BHD, QAR, KWD
    
    # Detailed Onboarding Answers
    starting_cash = Column(Float, default=10000.0)
    industry = Column(String, nullable=True)
    tax_registered = Column(Boolean, default=False)
    tax_number = Column(String, nullable=True)
    
    # Business Profile details (stored as text or simple JSON lists)
    income_sources = Column(String, nullable=True)
    major_expenses = Column(String, nullable=True)
    monthly_budget = Column(Float, default=0.0)
    
    onboarding_complete = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    # --- Mandatory login verification via emailed one-time code ---
    otp_code = Column(String, nullable=True)          # the current 6-digit code, cleared after use
    otp_expires_at = Column(DateTime, nullable=True)   # code is invalid after this timestamp
