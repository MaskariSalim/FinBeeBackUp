from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime

class BusinessCreate(BaseModel):
    name: str = Field(..., min_length=2, example="Al Noor Logistics")
    industry: str = Field(..., example="Retail & E-commerce")
    country: str = Field(..., example="Oman")
    currency: str = Field(..., example="OMR")
    starting_cash: float = Field(default=10000.0, ge=0)
    monthly_budget: float = Field(default=0.0, ge=0)
    vat_registered: bool = Field(default=False)
    vat_number: Optional[str] = Field(default=None)
    months_founded: int = Field(default=1, ge=1)

class BusinessResponse(BaseModel):
    id: int
    name: str
    owner_id: int
    industry: Optional[str]
    country: str
    currency: str
    starting_cash: float
    monthly_budget: float
    vat_registered: bool
    vat_number: Optional[str]
    months_founded: int
    created_at: datetime
    active_role: Optional[str] = "Owner"

    class Config:
        from_attributes = True

class TeammateInvite(BaseModel):
    username_or_email: str = Field(..., example="ali")
    role: str = Field(..., example="Accountant")  # Accountant, Auditor, Staff

class TeammateResponse(BaseModel):
    user_id: int
    username: str
    email: str
    role: str

    class Config:
        from_attributes = True