from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.database.connection import get_db
from app.schemas.transaction_schema import VatSummaryResponse
from app.services.tax_service import TaxService
from app.utils.security import get_current_user, get_current_business
from app.models.user import User
from app.models.business import Business
from app.models.transaction import Transaction
from app.constants.vat import GCC_TAX_PROFILES
from app.schemas.tax_schema import BusinessTaxProfileResponse, BusinessTaxProfileUpdate, CorporateTaxSummaryResponse
from app.services.corporate_tax_service import CorporateTaxService
from app.models.business import BusinessTaxProfile

router = APIRouter(prefix="/tax", tags=["Tax"])

@router.get("/summary", response_model=VatSummaryResponse)
def get_tax_summary(
    db: Session = Depends(get_db), 
    current_business: Business = Depends(get_current_business)
):
    return TaxService.calculate_vat_summary(db, current_business)

@router.get("/filing-report")
def get_vat_filing_report(
    db: Session = Depends(get_db),
    current_business: Business = Depends(get_current_business)
):
    tax_profile = GCC_TAX_PROFILES.get(current_business.country, {"rate": 0.05})
    vat_rate = tax_profile["rate"]
    
    # 1. Box 1: Standard Rated Sales
    sales = db.query(
        func.sum(Transaction.amount),
        func.sum(Transaction.vat_amount)
    ).filter(
        Transaction.business_id == current_business.id,
        Transaction.transaction_type == "income",
        Transaction.vat_applicable == True
    ).first()
    
    sales_total = sales[0] or 0.0
    sales_vat = sales[1] or 0.0
    
    # 2. Box 2: Zero Rated / Exempt Sales
    exempt_sales_total = db.query(func.sum(Transaction.amount)).filter(
        Transaction.business_id == current_business.id,
        Transaction.transaction_type == "income",
        Transaction.vat_applicable == False
    ).scalar() or 0.0

    # 3. Box 3: Standard Rated Purchases
    purchases = db.query(
        func.sum(Transaction.amount),
        func.sum(Transaction.vat_amount)
    ).filter(
        Transaction.business_id == current_business.id,
        Transaction.transaction_type.in_(["expense", "purchase", "operational"]),
        Transaction.vat_applicable == True
    ).first()
    
    purch_total = purchases[0] or 0.0
    purch_vat = purchases[1] or 0.0

    # 4. Box 4: Zero Rated Purchases
    exempt_purch_total = db.query(func.sum(Transaction.amount)).filter(
        Transaction.business_id == current_business.id,
        Transaction.transaction_type.in_(["expense", "purchase", "operational"]),
        Transaction.vat_applicable == False
    ).scalar() or 0.0

    net_vat_due = sales_vat - purch_vat

    return {
        "country": current_business.country,
        "company_name": current_business.name,
        "vat_number": current_business.vat_number or "NOT REGISTERED",
        "currency": current_business.currency,
        "filing_period": "Current Quarter (Simulated)",
        "boxes": {
            "1_standard_rated_sales": {
                "description": "Standard rated supplies subject to standard VAT rate",
                "net_amount": round(sales_total - sales_vat, 3),
                "vat_amount": round(sales_vat, 3)
            },
            "2_exempt_sales": {
                "description": "Exempt or Zero-rated supplies",
                "net_amount": round(exempt_sales_total, 3),
                "vat_amount": 0.0
            },
            "3_standard_rated_purchases": {
                "description": "Standard rated purchases on which input tax is claimed",
                "net_amount": round(purch_total - purch_vat, 3),
                "vat_amount": round(purch_vat, 3)
            },
            "4_exempt_purchases": {
                "description": "Purchases exempt from VAT or not subject to VAT",
                "net_amount": round(exempt_purch_total, 3),
                "vat_amount": 0.0
            },
            "5_net_vat_due": {
                "description": "Net tax payable (or reclaimable) to Tax Authority",
                "vat_payable": round(net_vat_due, 3)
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
    
    for field, value in profile_data.dict(exclude_unset=True).items():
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