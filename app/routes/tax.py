from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from datetime import datetime
from typing import Optional
from app.database.connection import get_db
from app.schemas.transaction_schema import TaxSummaryResponse
from app.services.tax_service import TaxService
from app.utils.security import get_current_business
from app.models.business import Business
from app.schemas.tax_schema import BusinessTaxProfileResponse, BusinessTaxProfileUpdate, CorporateTaxSummaryResponse
from app.services.corporate_tax_service import CorporateTaxService
from app.models.business import BusinessTaxProfile

router = APIRouter(prefix="/tax", tags=["Tax"])

@router.get("/summary", response_model=TaxSummaryResponse)
def get_tax_summary(
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    db: Session = Depends(get_db), 
    current_business: Business = Depends(get_current_business)
):
    return TaxService.calculate_tax_summary(db, current_business, start_date=start_date, end_date=end_date)

@router.get("/filing-report")
def get_tax_filing_report(
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    db: Session = Depends(get_db),
    current_business: Business = Depends(get_current_business)
):
    """
    Generates a profit-based tax filing summary.
    """
    summary = TaxService.calculate_tax_summary(db, current_business, start_date=start_date, end_date=end_date)
    period_label = "All available transactions"
    if start_date or end_date:
        start_label = start_date.date().isoformat() if start_date else "beginning"
        end_label = end_date.date().isoformat() if end_date else "present"
        period_label = f"{start_label} to {end_label}"

    return {
        "country": current_business.country,
        "company_name": current_business.name,
        "tax_number": current_business.tax_number or "NOT REGISTERED",
        "currency": current_business.currency,
        "filing_period": period_label,
        "boxes": {
            "1_gross_revenue": {
                "description": "Total company revenue for the selected period",
                "net_amount": summary.gross_revenue,
                "tax_amount": 0.0
            },
            "2_total_expenses": {
                "description": "Total deductible expenses recorded for the selected period",
                "net_amount": summary.total_expenses,
                "tax_amount": 0.0
            },
            "3_profit": {
                "description": "Profit before corporate tax",
                "net_amount": summary.profit,
                "tax_amount": 0.0
            },
            "4_tax_payable": {
                "description": "Corporate tax payable at 5% of profit",
                "net_amount": summary.profit,
                "tax_payable": summary.tax_payable
            }
        }
    }


@router.get("/profile", response_model=BusinessTaxProfileResponse)
def get_business_tax_profile(
    db: Session = Depends(get_db),
    current_business: Business = Depends(get_current_business)
):
    profile = db.query(BusinessTaxProfile).filter(BusinessTaxProfile.business_id == current_business.id).first()
    if not profile:
        profile = BusinessTaxProfile(
            business_id=current_business.id,
            share_capital=current_business.starting_cash or 10000.0
        )
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile


@router.post("/profile", response_model=BusinessTaxProfileResponse)
def update_business_tax_profile(
    profile_data: BusinessTaxProfileUpdate,
    db: Session = Depends(get_db),
    current_business: Business = Depends(get_current_business)
):
    profile = db.query(BusinessTaxProfile).filter(BusinessTaxProfile.business_id == current_business.id).first()
    if not profile:
        profile = BusinessTaxProfile(business_id=current_business.id)
        db.add(profile)
        db.commit()
        db.refresh(profile)
    
    for field, value in profile_data.model_dump(exclude_unset=True).items():
        setattr(profile, field, value)
    
    db.commit()
    db.refresh(profile)
    return profile


@router.get("/corporate-summary", response_model=CorporateTaxSummaryResponse)
def get_corporate_tax_summary(
    year: int,
    db: Session = Depends(get_db),
    current_business: Business = Depends(get_current_business)
):
    return CorporateTaxService.calculate_corporate_tax(db, current_business, year)

