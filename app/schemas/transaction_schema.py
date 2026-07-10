from pydantic import BaseModel, Field, EmailStr
from datetime import datetime
from typing import List, Dict, Optional

# --- User Auth & Profile Schemas ---
class UserRegister(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, example="salim")
    email: EmailStr = Field(..., example="salim@sme.om")
    password: str = Field(..., min_length=6, example="oman1234")
    country: str = Field(..., example="Oman")  # Oman, KSA, UAE, Bahrain, Qatar, Kuwait

class UserLogin(BaseModel):
    username: str = Field(..., example="salim")  # Can be username or email
    password: str = Field(..., example="oman1234")

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"

# --- 2FA Schemas (email one-time code) ---
class LoginResponse(BaseModel):
    # Returned by /auth/login. Exactly one of the two "modes" below applies:
    #   - mfa_required=True  -> a code was emailed; use mfa_token with /auth/2fa/verify
    #   - mfa_required=False -> access_token is already a full session token (should not normally happen, 2FA is mandatory)
    mfa_required: bool
    mfa_token: Optional[str] = Field(default=None, example="eyJhbGciOi...")
    access_token: Optional[str] = None
    token_type: str = "bearer"

class OtpVerifyRequest(BaseModel):
    mfa_token: str = Field(..., example="eyJhbGciOi...")
    code: str = Field(..., min_length=6, max_length=6, example="123456")

class UserOnboard(BaseModel):
    starting_cash: float = Field(..., ge=0, example=15000.0)
    industry: str = Field(..., example="Technology Retail")
    vat_registered: bool = Field(default=False, example=True)
    vat_number: Optional[str] = Field(default=None, example="OM123456789")
    income_sources: Optional[str] = Field(default=None, example="Software consulting, retail hardware sales")
    major_expenses: Optional[str] = Field(default=None, example="Office rent, server hosting, employee payroll")
    monthly_budget: float = Field(default=0.0, ge=0, example=2500.0)
    months_founded: int = Field(default=1, ge=1, example=18)

class UserProfileResponse(BaseModel):
    id: int
    username: str
    email: str
    country: str
    currency: str
    starting_cash: float
    industry: Optional[str] = None
    vat_registered: bool
    vat_number: Optional[str] = None
    income_sources: Optional[str] = None
    major_expenses: Optional[str] = None
    monthly_budget: float
    onboarding_complete: bool
    created_at: datetime
    access_token: Optional[str] = None

    class Config:
        from_attributes = True

# --- Transaction Schemas ---
class TransactionCreate(BaseModel):
    title: str = Field(..., example="Rent payment")
    amount: float = Field(..., gt=0, example=500.0)
    transaction_type: str = Field(..., example="expense")  # income, expense, purchase, operational
    category: str = Field(..., example="Rent & Utilities")
    vat_applicable: bool = Field(default=False, example=True)
    invoice_attached: bool = Field(default=False, example=True)
    
    # Detailed Accounting Fields
    partner_name: str = Field(..., example="Al Habib Realtors")
    reference_number: Optional[str] = Field(default=None, example="RENT-4991")
    payment_method: str = Field(default="Bank Transfer", example="Bank Transfer")  # Bank Transfer, Card, Cash
    status: str = Field(default="Paid", example="Paid")  # Paid, Pending
    description: Optional[str] = Field(default=None, example="Muscat office space rental Q2")
    created_at: Optional[datetime] = None

class TransactionResponse(BaseModel):
    id: int
    user_id: int
    title: str
    amount: float
    transaction_type: str
    category: str
    vat_applicable: bool
    vat_amount: float
    invoice_attached: bool
    partner_name: str
    reference_number: Optional[str]
    payment_method: str
    status: str
    description: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True

# --- Audit Flag Schemas ---
class AuditFlagResponse(BaseModel):
    id: int
    transaction_id: int
    warning_type: str
    message: str
    created_at: datetime

    class Config:
        from_attributes = True

# --- Summary Schemas ---
class ExpenseBreakdown(BaseModel):
    cogs: float = 0.0
    operating_expenses: float = 0.0

class CashFlowMetrics(BaseModel):
    cash_position: float = 0.0
    burn_rate: float = 0.0
    runway: float = 0.0  # in months, or 999 if infinite

class FinancialSummaryResponse(BaseModel):
    gross_revenue: float
    net_profit: float
    profit_margin: float
    expense_breakdown: ExpenseBreakdown
    cash_flow: CashFlowMetrics
    currency: str

# --- VAT Schemas ---
class VatSummaryResponse(BaseModel):
    input_vat: float
    output_vat: float
    net_vat_payable: float
    vat_rate: float
    threshold_reached: bool
    threshold_limit: float
    currency: str

# --- Dashboard Unified Schema ---
class DashboardResponse(BaseModel):
    summary: FinancialSummaryResponse
    vat: VatSummaryResponse
    recent_transactions: List[TransactionResponse]
    audit_flags: List[AuditFlagResponse]
    user_profile: UserProfileResponse

class UserUpdate(BaseModel):
    username: Optional[str] = None
    email: Optional[EmailStr] = None

class PasswordChange(BaseModel):
    old_password: str
    new_password: str