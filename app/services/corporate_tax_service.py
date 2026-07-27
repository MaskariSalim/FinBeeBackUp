from sqlalchemy.orm import Session
from sqlalchemy import extract, func
from datetime import date, datetime
from typing import List

from app.models.transaction import Transaction
from app.models.business import Business, BusinessTaxProfile
from app.schemas.tax_schema import CorporateTaxSummaryResponse
from app.services.tax_math import CORPORATE_TAX_RATE, corporate_tax_payable, money_float, quantize_omr, to_decimal

class CorporateTaxService:
    @staticmethod
    def _net_amount(tx: Transaction):
        return to_decimal(tx.amount)

    @staticmethod
    def calculate_corporate_tax(db: Session, business: Business, year: int) -> CorporateTaxSummaryResponse:
        # 1. Fetch tax profile
        profile = db.query(BusinessTaxProfile).filter(BusinessTaxProfile.business_id == business.id).first()
        if not profile:
            # Fallback if missing
            profile = BusinessTaxProfile(
                business_id=business.id,
                share_capital=business.starting_cash or 10000.0,
                employee_headcount=5,
                is_restricted_category=False,
                saudi_gcc_ownership_pct=100.0
            )

        # 2. Fetch all transactions up to the end of the selected year
        all_transactions = db.query(Transaction).filter(
            Transaction.business_id == business.id,
            extract('year', Transaction.created_at) <= year
        ).all()

        transactions_current = [t for t in all_transactions if t.created_at.year == year]
        transactions_prior = [t for t in all_transactions if t.created_at.year < year]

        # 3. Calculate Financial Metrics
        revenue = quantize_omr(sum(CorporateTaxService._net_amount(t) for t in transactions_current if t.transaction_type == "income" and t.category != "Long-Term Loans"))
        cogs = quantize_omr(sum(CorporateTaxService._net_amount(t) for t in transactions_current if (t.transaction_type == "purchase" or t.category == "COGS") and t.category not in ["Fixed Assets (PPE)", "Long-Term Loans"]))
        total_opex = quantize_omr(sum(CorporateTaxService._net_amount(t) for t in transactions_current if t.transaction_type in ["expense", "operational"] and t.category not in ["COGS", "Fixed Assets (PPE)", "Long-Term Loans"]))
        
        # EBITDA = GP - OPEX = (Revenue - COGS) - OPEX
        ebitda = revenue - (cogs + total_opex)
        
        # Net Taxable Income (NTI) = Total Revenue - Allowable Operating Expenses - Tax Deductions
        allowable_opex = cogs + total_opex
        tax_deductions = to_decimal(getattr(profile, "tax_deductions", 0.0) or 0.0)
        nti = revenue - allowable_opex - tax_deductions
        taxable_profit = max(to_decimal("0.000"), nti)

        # Prior Retained Earnings
        prior_income = quantize_omr(sum(CorporateTaxService._net_amount(t) for t in transactions_prior if t.transaction_type == "income" and t.category != "Long-Term Loans"))
        prior_cogs = quantize_omr(sum(CorporateTaxService._net_amount(t) for t in transactions_prior if (t.transaction_type == "purchase" or t.category == "COGS") and t.category not in ["Fixed Assets (PPE)", "Long-Term Loans"]))
        prior_opex = quantize_omr(sum(CorporateTaxService._net_amount(t) for t in transactions_prior if t.transaction_type in ["expense", "operational"] and t.category not in ["COGS", "Fixed Assets (PPE)", "Long-Term Loans"]))
        beginning_retained_earnings = prior_income - (prior_cogs + prior_opex)
        # Note: net_profit here is EBITDA. We'll add ending retained earnings calculation
        ending_retained_earnings = beginning_retained_earnings + ebitda

        # Fixed Assets (PPE)
        fixed_assets = quantize_omr(sum(to_decimal(t.amount) for t in all_transactions if t.category == "Fixed Assets (PPE)"))

        # 4. Regional Tax Calculations (Strictly Oman)
        country = business.country
        currency = business.currency
        if country != "Oman":
            raise ValueError(f"Country '{country}' not supported under the Oman-strict configuration.")

        # Initialize defaults
        cit_rate = to_decimal("0.15")
        zakat_liability = to_decimal("0.000")
        compliance_warnings = []
        
        # Concession check (SME Concession - Article 159bis)
        share_cap = profile.share_capital if profile.share_capital > 0 else (business.starting_cash or 0.0)
        riyada_registered = getattr(profile, "riyada_registered", False) or False
        
        # Check if the business industry suggests petroleum exploration/production (55% rate - Article 114)
        is_petroleum = False
        if business.industry:
            ind_lower = business.industry.lower()
            if "petroleum" in ind_lower or "oil" in ind_lower or "gas" in ind_lower:
                is_petroleum = True

        # SME Concession Eligibility Logic: Riyada Registered AND Capital <= 50,000 OMR AND Annual Revenue <= 100,000 OMR
        oman_sme_eligible = (
            riyada_registered and
            share_cap <= 50000.0 and
            revenue <= 100000.0 and
            not is_petroleum
        )

        if is_petroleum:
            cit_rate = to_decimal("0.55")
            compliance_warnings.append("Applied Oman Petroleum Exploration Corporate Tax Rate of 55%.")
        elif oman_sme_eligible:
            cit_rate = to_decimal("0.03")
            compliance_warnings.append("Applied Oman SME Concessionary Rate of 3%. Ensure OTA SME card is active.")
        else:
            cit_rate = to_decimal("0.15")
            if not riyada_registered:
                compliance_warnings.append("Oman: Riyada registration is not confirmed (required for SME concession).")
            if share_cap > 50000.0:
                compliance_warnings.append("Oman: Capital exceeds OMR 50,000 limit for SME concession.")
            if revenue > 100000.0:
                compliance_warnings.append("Oman: Annual revenue exceeds OMR 100,000 limit for SME concession.")
            if getattr(profile, "is_restricted_category", False):
                compliance_warnings.append("Oman: Operating in restricted industry (Banking/Mining/Public Utilities).")
        
        corporate_tax_liability = taxable_profit * cit_rate
        
        # NPAT = EBITDA - D&A - Tax Liability
        depreciation_amortization = to_decimal(getattr(profile, "depreciation_amortization", 0.0) or 0.0)
        npat = ebitda - depreciation_amortization - corporate_tax_liability

        # Withholding Tax (WHT) Warning - Article 52 & 53
        wht_categories = ["Technology & Software", "Royalties", "Management Fees", "Research & Development"]
        has_wht_potential = any(
            t.category in wht_categories 
            for t in transactions_current 
            if t.transaction_type in ["expense", "purchase", "operational"]
        )
        if has_wht_potential:
            compliance_warnings.append("Oman: Payments for software, royalties, management fees, or R&D to non-residents are subject to 10% Withholding Tax (WHT). Ensure tax is withheld and remitted to the Tax Authority within 14 days.")

        total_liability = corporate_tax_liability + zakat_liability

        # 5. Deadline and Countdown Logic
        # Deadline date is year+1 of the selected fiscal year (April 30)
        deadline_date = date(year + 1, 4, 30)
        today = date.today()
        
        days_remaining = (deadline_date - today).days
        if days_remaining < 0:
            days_remaining = 0
            compliance_warnings.insert(0, f"Filing is OVERDUE! Deadline was {deadline_date.strftime('%d %B %Y')}. File immediately to avoid penalties.")

        return CorporateTaxSummaryResponse(
            country=country,
            currency=currency,
            year=year,
            gross_revenue=money_float(revenue),
            net_profit=money_float(npat),
            taxable_profit=money_float(taxable_profit),
            oman_sme_eligible=oman_sme_eligible,
            uae_is_free_zone=None,
            uae_qfzp_eligible=None,
            uae_sbr_elected=None,
            uae_sbr_eligible=None,
            saudi_ownership_pct=None,
            foreign_ownership_pct=None,
            saudi_zakat_base=None,
            saudi_zakat_liability=None,
            saudi_cit_liability=None,
            saudi_is_rhq=None,
            bahrain_pillar2_active=None,
            cit_rate_applied=float(cit_rate),
            corporate_tax_liability=money_float(corporate_tax_liability),
            zakat_liability=0.0,
            total_liability=money_float(total_liability),
            filing_deadline=deadline_date.strftime('%Y-%m-%d'),
            days_remaining=days_remaining,
            compliance_warnings=compliance_warnings
        )

