from sqlalchemy.orm import Session
from sqlalchemy import extract, func
from datetime import date, datetime
from typing import List

from app.models.transaction import Transaction
from app.models.business import Business, BusinessTaxProfile
from app.schemas.tax_schema import CorporateTaxSummaryResponse

class CorporateTaxService:
    @staticmethod
    def calculate_corporate_tax(db: Session, business: Business, year: int) -> CorporateTaxSummaryResponse:
        # 1. Fetch tax profile
        profile = db.query(BusinessTaxProfile).filter(BusinessTaxProfile.business_id == business.id).first()
        if not profile:
            # Fallback if missing
            profile = BusinessTaxProfile(
                business_id=business.id,
                share_capital=business.starting_cash or 10000.0,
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
        revenue = sum(t.amount for t in transactions_current if t.transaction_type == "income" and t.category != "Long-Term Loans")
        cogs = sum(t.amount for t in transactions_current if (t.transaction_type == "purchase" or t.category == "COGS") and t.category not in ["Fixed Assets (PPE)", "Long-Term Loans"])
        total_opex = sum(t.amount for t in transactions_current if t.transaction_type in ["expense", "operational"] and t.category not in ["COGS", "Fixed Assets (PPE)", "Long-Term Loans"])
        
        net_profit = revenue - (cogs + total_opex)
        taxable_profit = max(0.0, net_profit)

        # Prior Retained Earnings
        prior_income = sum(t.amount for t in transactions_prior if t.transaction_type == "income" and t.category != "Long-Term Loans")
        prior_cogs = sum(t.amount for t in transactions_prior if (t.transaction_type == "purchase" or t.category == "COGS") and t.category not in ["Fixed Assets (PPE)", "Long-Term Loans"])
        prior_opex = sum(t.amount for t in transactions_prior if t.transaction_type in ["expense", "operational"] and t.category not in ["COGS", "Fixed Assets (PPE)", "Long-Term Loans"])
        beginning_retained_earnings = prior_income - (prior_cogs + prior_opex)
        ending_retained_earnings = beginning_retained_earnings + net_profit

        # Fixed Assets (PPE)
        fixed_assets = sum(t.amount for t in all_transactions if t.category == "Fixed Assets (PPE)")

        # 4. Regional Tax Calculations
        country = business.country
        currency = business.currency

        # Initialize defaults
        cit_rate = 0.0
        corporate_tax_liability = 0.0
        zakat_liability = 0.0
        
        oman_sme_eligible = None
        uae_is_free_zone = None
        uae_qfzp_eligible = None
        uae_sbr_elected = None
        uae_sbr_eligible = None
        saudi_ownership_pct = None
        foreign_ownership_pct = None
        saudi_zakat_base = None
        saudi_zakat_liability = None
        saudi_cit_liability = None
        saudi_is_rhq = None
        bahrain_pillar2_active = None

        compliance_warnings = []
        deadline_month = 4
        deadline_day = 30

        if country == "Oman":
            deadline_month = 4
            deadline_day = 30
            # Concession check
            share_cap = profile.share_capital if profile.share_capital > 0 else (business.starting_cash or 0.0)
            oman_sme_eligible = (
                share_cap <= 60000.0 and
                revenue <= 150000.0 and
                profile.employee_headcount <= 25 and
                not profile.is_restricted_category
            )
            if oman_sme_eligible:
                cit_rate = 0.03
                compliance_warnings.append("Applied Oman SME Concessionary Rate of 3%. Ensure OTA SME card is active.")
            else:
                cit_rate = 0.15
                if share_cap > 60000.0:
                    compliance_warnings.append("Oman: Capital exceeds OMR 60,000 limit for SME concession.")
                if revenue > 150000.0:
                    compliance_warnings.append("Oman: Annual revenue exceeds OMR 150,000 limit for SME concession.")
                if profile.employee_headcount > 25:
                    compliance_warnings.append("Oman: Headcount exceeds 25 employees limit for SME concession.")
                if profile.is_restricted_category:
                    compliance_warnings.append("Oman: Operating in restricted industry (Banking/Mining/Public Utilities).")
            corporate_tax_liability = taxable_profit * cit_rate

        elif country == "UAE":
            deadline_month = 9
            deadline_day = 30
            uae_is_free_zone = profile.is_free_zone
            
            # SBR check (ends on or before Dec 31, 2026)
            uae_sbr_eligible = revenue < 3000000.0 and year <= 2026
            uae_sbr_elected = profile.elects_sbr and uae_sbr_eligible

            if uae_sbr_elected:
                cit_rate = 0.0
                corporate_tax_liability = 0.0
                compliance_warnings.append("UAE Small Business Relief elected. Taxable income treated as zero.")
            elif uae_is_free_zone:
                # QFZP rules
                uae_qfzp_eligible = (
                    profile.has_economic_substance and
                    profile.only_qualifying_activities and
                    profile.passes_de_minimis
                )
                if uae_qfzp_eligible:
                    cit_rate = 0.0
                    corporate_tax_liability = 0.0
                    compliance_warnings.append("UAE Free Zone QFZP status active. 0% Corporate Tax holiday applied.")
                else:
                    cit_rate = 0.09
                    corporate_tax_liability = taxable_profit * cit_rate
                    compliance_warnings.append("UAE Free Zone: Failed QFZP substance, activity, or de minimis test. Standard 9% rate applies.")
            else:
                # Mainland bands
                cit_rate = 0.09
                if taxable_profit <= 375000.0:
                    corporate_tax_liability = 0.0
                else:
                    corporate_tax_liability = (taxable_profit - 375000.0) * 0.09
                compliance_warnings.append("UAE Mainland: 0% up to AED 375k; 9% on excess. Registration mandatory for all entities.")

        elif country == "Saudi Arabia":
            deadline_month = 4
            deadline_day = 30
            saudi_ownership_pct = profile.saudi_gcc_ownership_pct
            foreign_ownership_pct = 100.0 - saudi_ownership_pct
            saudi_is_rhq = profile.is_rhq
            
            # Zakat Calculation on Zakat Base
            # Base = Capital + Provisions + Retained Earnings - Net Fixed Assets
            share_cap = profile.share_capital if profile.share_capital > 0 else (business.starting_cash or 0.0)
            saudi_zakat_base = share_cap + profile.provisions + ending_retained_earnings - fixed_assets
            
            if saudi_zakat_base > 0:
                saudi_zakat_liability = saudi_zakat_base * 0.025
            else:
                saudi_zakat_base = max(0.0, saudi_zakat_base)
                saudi_zakat_liability = 0.0

            # CIT Calculation
            if saudi_is_rhq:
                saudi_cit_liability = 0.0
                compliance_warnings.append("Saudi: Regional Headquarters (RHQ) Riyadh 30-year corporate tax exemption applied.")
            else:
                saudi_cit_liability = taxable_profit * 0.20

            # Proportional Split
            zakat_liability = saudi_zakat_liability * (saudi_ownership_pct / 100.0)
            corporate_tax_liability = saudi_cit_liability * (foreign_ownership_pct / 100.0)
            cit_rate = 0.20
            
            compliance_warnings.append(f"Saudi mixed entity: Zakat on {saudi_ownership_pct}% Saudi share; 20% CIT on {foreign_ownership_pct}% Foreign share.")

        elif country == "Bahrain":
            deadline_month = 9
            deadline_day = 30
            bahrain_pillar2_active = profile.is_multinational_pillar2
            if bahrain_pillar2_active:
                cit_rate = 0.15
                corporate_tax_liability = taxable_profit * 0.15
                compliance_warnings.append("Bahrain: OECD Pillar 2 Active. 15% Top-Up tax applied on multinational group.")
            else:
                cit_rate = 0.0
                corporate_tax_liability = 0.0
                compliance_warnings.append("Bahrain mainland: Standard corporate tax is 0%.")

        elif country == "Qatar":
            deadline_month = 4
            deadline_day = 30
            foreign_ownership_pct = profile.foreign_ownership_pct
            saudi_ownership_pct = 100.0 - foreign_ownership_pct
            
            cit_rate = 0.10
            # 10% applied only to foreign ownership share
            corporate_tax_liability = (taxable_profit * 0.10) * (foreign_ownership_pct / 100.0)
            
            compliance_warnings.append(f"Qatar: 10% CIT applied to {foreign_ownership_pct}% Foreign shareholder share. Wholly local entities exempt.")

        elif country == "Kuwait":
            deadline_month = 4
            deadline_day = 15 # Kuwait April 15
            foreign_ownership_pct = profile.foreign_ownership_pct
            saudi_ownership_pct = 100.0 - foreign_ownership_pct
            
            cit_rate = 0.15
            # 15% CIT applied only to foreign corporate bodies
            corporate_tax_liability = (taxable_profit * 0.15) * (foreign_ownership_pct / 100.0)
            
            if foreign_ownership_pct == 0.0:
                # Contribute to KFAS (1%) and National Employment
                zakat_liability = taxable_profit * 0.01
                compliance_warnings.append("Kuwait: Wholly local company. 1% contribution computed for scientific/scientific advancements.")
            else:
                compliance_warnings.append(f"Kuwait: 15% CIT applied to {foreign_ownership_pct}% Foreign corporate body share.")

        total_liability = corporate_tax_liability + zakat_liability

        # 5. Deadline and Countdown Logic
        # Deadline date is year+1 of the selected fiscal year
        deadline_date = date(year + 1, deadline_month, deadline_day)
        today = date.today()
        
        days_remaining = (deadline_date - today).days
        if days_remaining < 0:
            days_remaining = 0
            compliance_warnings.insert(0, f"Filing is OVERDUE! Deadline was {deadline_date.strftime('%d %B %Y')}. File immediately to avoid penalties.")

        return CorporateTaxSummaryResponse(
            country=country,
            currency=currency,
            year=year,
            gross_revenue=revenue,
            net_profit=net_profit,
            taxable_profit=taxable_profit,
            oman_sme_eligible=oman_sme_eligible,
            uae_is_free_zone=uae_is_free_zone,
            uae_qfzp_eligible=uae_qfzp_eligible,
            uae_sbr_elected=uae_sbr_elected,
            uae_sbr_eligible=uae_sbr_eligible,
            saudi_ownership_pct=saudi_ownership_pct,
            foreign_ownership_pct=foreign_ownership_pct,
            saudi_zakat_base=saudi_zakat_base,
            saudi_zakat_liability=saudi_zakat_liability,
            saudi_cit_liability=saudi_cit_liability,
            saudi_is_rhq=saudi_is_rhq,
            bahrain_pillar2_active=bahrain_pillar2_active,
            cit_rate_applied=cit_rate,
            corporate_tax_liability=round(corporate_tax_liability, 3),
            zakat_liability=round(zakat_liability, 3),
            total_liability=round(total_liability, 3),
            filing_deadline=deadline_date.strftime('%Y-%m-%d'),
            days_remaining=days_remaining,
            compliance_warnings=compliance_warnings
        )