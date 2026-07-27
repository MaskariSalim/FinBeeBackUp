from pydantic import BaseModel, Field, EmailStr, field_validator
from datetime import datetime
from decimal import Decimal
from typing import List, Dict, Optional
import re

COMMON_PASSWORDS = {
    "password",
    "password1",
    "password123",
    "qwerty",
    "qwerty123",
    "admin",
    "admin123",
    "letmein",
    "welcome",
    "welcome1",
    "oman1234",
    "omanpassword",
}

def validate_strong_password(value: str) -> str:
    password = value or ""
    lowered = password.lower()
    if lowered in COMMON_PASSWORDS:
        raise ValueError("Password is too common.")
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if not re.search(r"[A-Z]", password):
        raise ValueError("Password must contain at least one uppercase letter.")
    if not re.search(r"[a-z]", password):
        raise ValueError("Password must contain at least one lowercase letter.")
    if not re.search(r"\d", password):
        raise ValueError("Password must contain at least one number.")
    if not re.search(r"[^A-Za-z0-9]", password):
        raise ValueError("Password must contain at least one symbol.")
    return password

def validate_username(value: str) -> str:
    username = (value or "").strip()
    if len(username) < 3 or len(username) > 50:
        raise ValueError("Username must be between 3 and 50 characters.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", username):
        raise ValueError("Username can only contain letters, numbers, dots, underscores, and hyphens.")
    return username

# --- User Auth & Profile Schemas ---
class UserRegister(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, example="salim")
    email: EmailStr = Field(..., example="salim@sme.om")
    password: str = Field(..., min_length=8, example="Oman1234!")
    country: str = Field(..., example="Oman")  # Oman, KSA, UAE, Bahrain, Qatar, Kuwait

    @field_validator("password")
    @classmethod
    def password_strength(cls, value: str) -> str:
        return validate_strong_password(value)

    @field_validator("username")
    @classmethod
    def username_format(cls, value: str) -> str:
        return validate_username(value)

class UserLogin(BaseModel):
    username: str = Field(..., example="salim")  # Can be username or email
    password: str = Field(..., example="Oman1234!")

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"

# --- Login verification schemas (emailed one-time code) ---
class LoginResponse(BaseModel):
    # Returned by /auth/login. Exactly one of the two "modes" below applies:
    #   - mfa_required=True  -> a code was emailed; use mfa_token with /auth/2fa/verify
    #   - mfa_required=False -> access_token is already a full session token (should not normally happen, verification is mandatory)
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
    tax_registered: bool = Field(default=False, example=True)
    tax_number: Optional[str] = Field(default=None, example="OM123456789")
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
    tax_registered: bool
    tax_number: Optional[str] = None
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
    amount: Decimal = Field(..., gt=0, example=500.0)
    transaction_type: str = Field(..., example="expense")  # income, expense, purchase, operational
    category: str = Field(..., example="Rent & Utilities")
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
    net_amount: float = 0.0
    transaction_type: str
    category: str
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

class MonthlyDataPoint(BaseModel):
    month: str
    income: float
    expenses: float

class FinancialSummaryResponse(BaseModel):
    gross_revenue: float
    net_profit: float
    profit_margin: float
    gross_profit: float
    gross_margin: float
    ebitda: float
    npat: float
    net_profit_margin: float
    current_ratio: float
    quick_ratio: float
    operating_cash_flow_ratio: float
    expense_breakdown: ExpenseBreakdown
    cash_flow: CashFlowMetrics
    currency: str
    monthly_trend: List[MonthlyDataPoint] = []
    explanation: Dict[str, str] = {}

# --- Tax Schemas ---
class TaxSummaryResponse(BaseModel):
    gross_revenue: float
    total_expenses: float
    profit: float
    tax_payable: float
    profit_after_tax: float
    tax_rate: float
    currency: str

# --- Dashboard Unified Schema ---
class DashboardResponse(BaseModel):
    summary: FinancialSummaryResponse
    tax: TaxSummaryResponse
    recent_transactions: List[TransactionResponse]
    audit_flags: List[AuditFlagResponse]
    user_profile: UserProfileResponse

class UserUpdate(BaseModel):
    username: Optional[str] = None
    email: Optional[EmailStr] = None

    @field_validator("username")
    @classmethod
    def username_update_format(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        return validate_username(value)

class PasswordChange(BaseModel):
    old_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def new_password_strength(cls, value: str) -> str:
        return validate_strong_password(value)

