from pydantic import BaseModel, Field
from typing import Optional, List

class BusinessTaxProfileResponse(BaseModel):
    id: int
    business_id: int
    share_capital: float
    employee_headcount: int
    is_restricted_category: bool
    riyada_registered: bool
    tax_deductions: float
    depreciation_amortization: float
    current_assets: float
    current_liabilities: float
    inventory: float
    operating_cash_flow: float
    is_free_zone: bool
    has_economic_substance: bool
    only_qualifying_activities: bool
    passes_de_minimis: bool
    elects_sbr: bool
    saudi_gcc_ownership_pct: float
    is_rhq: bool
    provisions: float
    is_multinational_pillar2: bool
    foreign_ownership_pct: float

    class Config:
        from_attributes = True

class BusinessTaxProfileUpdate(BaseModel):
    share_capital: Optional[float] = None
    employee_headcount: Optional[int] = None
    is_restricted_category: Optional[bool] = None
    riyada_registered: Optional[bool] = None
    tax_deductions: Optional[float] = None
    depreciation_amortization: Optional[float] = None
    current_assets: Optional[float] = None
    current_liabilities: Optional[float] = None
    inventory: Optional[float] = None
    operating_cash_flow: Optional[float] = None
    is_free_zone: Optional[bool] = None
    has_economic_substance: Optional[bool] = None
    only_qualifying_activities: Optional[bool] = None
    passes_de_minimis: Optional[bool] = None
    elects_sbr: Optional[bool] = None
    saudi_gcc_ownership_pct: Optional[float] = None
    is_rhq: Optional[bool] = None
    provisions: Optional[float] = None
    is_multinational_pillar2: Optional[bool] = None
    foreign_ownership_pct: Optional[float] = None

class CorporateTaxSummaryResponse(BaseModel):
    country: str
    currency: str
    year: int
    gross_revenue: float
    net_profit: float
    taxable_profit: float
    
    # Oman specific
    oman_sme_eligible: Optional[bool] = None
    
    # UAE specific
    uae_is_free_zone: Optional[bool] = None
    uae_qfzp_eligible: Optional[bool] = None
    uae_sbr_elected: Optional[bool] = None
    uae_sbr_eligible: Optional[bool] = None
    
    # Saudi specific
    saudi_ownership_pct: Optional[float] = None
    foreign_ownership_pct: Optional[float] = None
    saudi_zakat_base: Optional[float] = None
    saudi_zakat_liability: Optional[float] = None
    saudi_cit_liability: Optional[float] = None
    saudi_is_rhq: Optional[bool] = None
    
    # Bahrain specific
    bahrain_pillar2_active: Optional[bool] = None
    
    # General CIT and Zakat liability
    cit_rate_applied: float
    corporate_tax_liability: float
    zakat_liability: float
    total_liability: float
    
    # Deadlines and warnings
    filing_deadline: str
    days_remaining: int
    compliance_warnings: List[str]
