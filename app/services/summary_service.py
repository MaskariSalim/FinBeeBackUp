from sqlalchemy.orm import Session
from sqlalchemy import func
from app.models.transaction import Transaction
from app.models.user import User
from app.models.business import Business
from app.schemas.transaction_schema import FinancialSummaryResponse, ExpenseBreakdown, CashFlowMetrics
from app.services.tax_math import money_float, quantize_omr, to_decimal
from datetime import datetime, timezone

class SummaryService:
    @staticmethod
    def calculate_summary(db: Session, business: Business) -> FinancialSummaryResponse:
        # Resolve User object to their active Business if passed (e.g. in legacy tests)
        from app.models.user import User
        if isinstance(business, User) or not hasattr(business, "months_founded"):
            from app.models.business import Business as BusinessModel, BusinessUser
            member = db.query(BusinessUser).filter(BusinessUser.user_id == business.id).first()
            if member:
                business = db.query(BusinessModel).filter(BusinessModel.id == member.business_id).first()

        # 1. Gross Revenue (sum of income transactions for this business, excluding loans)
        gross_revenue = float(quantize_omr(db.query(func.sum(Transaction.amount)).filter(
            Transaction.business_id == business.id,
            Transaction.transaction_type == "income",
            Transaction.category != "Long-Term Loans"
        ).scalar() or 0.0))

        # 2. COGS (sum of purchase transactions or transactions in COGS category, excluding PPE and loans)
        cogs = float(quantize_omr(db.query(func.sum(Transaction.amount)).filter(
            Transaction.business_id == business.id,
            ((Transaction.transaction_type == "purchase") | (Transaction.category == "COGS")),
            ~Transaction.category.in_(["Fixed Assets (PPE)", "Long-Term Loans"])
        ).scalar() or 0.0))

        # 3. Operating Expenses (sum of expense/operational transactions, excluding COGS, PPE, and loans)
        operating_expenses = float(quantize_omr(db.query(func.sum(Transaction.amount)).filter(
            Transaction.business_id == business.id,
            (Transaction.transaction_type.in_(["expense", "operational"])),
            ~Transaction.category.in_(["COGS", "Fixed Assets (PPE)", "Long-Term Loans"])
        ).scalar() or 0.0))

        # 4. Profitability & Performance Metrics
        gross_profit = gross_revenue - cogs
        gross_margin = (gross_profit / gross_revenue) * 100.0 if gross_revenue > 0 else 0.0
        ebitda = gross_profit - operating_expenses
        
        # Fetch business tax profile for tax and balance sheet inputs
        from app.models.business import BusinessTaxProfile
        profile = db.query(BusinessTaxProfile).filter(BusinessTaxProfile.business_id == business.id).first()
        if not profile:
            profile = BusinessTaxProfile(
                business_id=business.id,
                share_capital=business.starting_cash or 10000.0,
                employee_headcount=5,
                is_restricted_category=False,
                riyada_registered=False,
                tax_deductions=0.0,
                depreciation_amortization=0.0,
                current_assets=0.0,
                current_liabilities=0.0,
                inventory=0.0,
                operating_cash_flow=0.0
            )

        # Tax liability calculations (Oman regulatory framework)
        tax_deductions = getattr(profile, "tax_deductions", 0.0) or 0.0
        allowable_opex = cogs + operating_expenses
        nti = gross_revenue - allowable_opex - tax_deductions
        taxable_profit = max(0.0, nti)

        cit_rate = 0.15
        share_cap = profile.share_capital if profile.share_capital > 0 else (business.starting_cash or 0.0)
        riyada_registered = getattr(profile, "riyada_registered", False) or False
        
        is_petroleum = False
        if business.industry:
            ind_lower = business.industry.lower()
            if "petroleum" in ind_lower or "oil" in ind_lower or "gas" in ind_lower:
                is_petroleum = True

        # SME Concession Eligibility Logic: Riyada Registered AND Capital <= 50,000 OMR AND Annual Revenue <= 100,000 OMR
        oman_sme_eligible = (
            riyada_registered and
            share_cap <= 50000.0 and
            gross_revenue <= 100000.0 and
            not is_petroleum
        )

        if is_petroleum:
            cit_rate = 0.55
        elif oman_sme_eligible:
            cit_rate = 0.03
        else:
            cit_rate = 0.15

        tax_liability = taxable_profit * cit_rate
        
        depreciation_amortization = getattr(profile, "depreciation_amortization", 0.0) or 0.0
        npat = ebitda - depreciation_amortization - tax_liability
        net_profit_margin = (npat / gross_revenue) * 100.0 if gross_revenue > 0 else 0.0

        # 5. Liquidity & Working Capital Ratios
        current_assets = getattr(profile, "current_assets", 0.0) or 0.0
        current_liabilities = getattr(profile, "current_liabilities", 0.0) or 0.0
        inventory = getattr(profile, "inventory", 0.0) or 0.0
        
        operating_cash_flow = getattr(profile, "operating_cash_flow", 0.0) or 0.0
        if operating_cash_flow == 0.0:
            operating_cash_flow = gross_revenue - allowable_opex
            
        current_ratio = current_assets / current_liabilities if current_liabilities > 0 else 0.0
        quick_ratio = (current_assets - inventory) / current_liabilities if current_liabilities > 0 else 0.0
        operating_cash_flow_ratio = operating_cash_flow / current_liabilities if current_liabilities > 0 else 0.0

        # 6. Cash Position (Business-defined starting balance + NPAT)
        cash_position = business.starting_cash + npat

        # 7. Burn Rate (average monthly spending)
        oldest_expense = db.query(func.min(Transaction.created_at)).filter(
            Transaction.business_id == business.id,
            Transaction.transaction_type.in_(["expense", "purchase", "operational"])
        ).scalar()

        total_expenses = cogs + operating_expenses
        burn_rate = 0.0

        if total_expenses > 0:
            months_factor = max(1.0, float(business.months_founded or 1))
            if oldest_expense:
                now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
                days_diff = (now_naive - oldest_expense).days
                effective_days = max(30.0 * months_factor, float(days_diff))
                burn_rate = (total_expenses / effective_days) * 30.0
            else:
                burn_rate = total_expenses / months_factor

        # 8. Runway Safeguard
        runway = 999.0  # Represents positive cash generation / non-burning
        if burn_rate > 0:
            runway = float(cash_position / burn_rate)
            if runway < 0:
                runway = 0.0

        # Transparent Explanations
        explanation = {
            "net_taxable_income": f"Revenue ({gross_revenue:,.3f}) - Allowable OpEx ({allowable_opex:,.3f}) - Deductions ({tax_deductions:,.3f}) = {nti:,.3f}",
            "tax_liability": f"NTI ({taxable_profit:,.3f}) * Tax Rate ({cit_rate*100:.1f}%) = {tax_liability:,.3f}",
            "npat": f"EBITDA ({ebitda:,.3f}) - D&A ({depreciation_amortization:,.3f}) - Tax ({tax_liability:,.3f}) = {npat:,.3f}",
            "gross_margin": f"Gross Profit ({gross_profit:,.3f}) / Revenue ({gross_revenue:,.3f}) * 100 = {gross_margin:.2f}%" if gross_revenue > 0 else "N/A (Zero Revenue)",
            "net_profit_margin": f"NPAT ({npat:,.3f}) / Revenue ({gross_revenue:,.3f}) * 100 = {net_profit_margin:.2f}%" if gross_revenue > 0 else "N/A (Zero Revenue)",
            "current_ratio": f"Current Assets ({current_assets:,.3f}) / Current Liabilities ({current_liabilities:,.3f}) = {current_ratio:.2f}" if current_liabilities > 0 else "N/A (Zero Liabilities)",
            "quick_ratio": f"(Current Assets ({current_assets:,.3f}) - Inventory ({inventory:,.3f})) / Current Liabilities ({current_liabilities:,.3f}) = {quick_ratio:.2f}" if current_liabilities > 0 else "N/A (Zero Liabilities)",
            "operating_cash_flow_ratio": f"Operating Cash Flow ({operating_cash_flow:,.3f}) / Current Liabilities ({current_liabilities:,.3f}) = {operating_cash_flow_ratio:.2f}" if current_liabilities > 0 else "N/A (Zero Liabilities)"
        }

        # Compute monthly trend for dashboard charting
        from app.schemas.transaction_schema import MonthlyDataPoint
        from collections import defaultdict

        all_tx = db.query(Transaction).filter(
            Transaction.business_id == business.id
        ).all()

        trend_map = defaultdict(lambda: {"income": 0.0, "expenses": 0.0})
        for t in all_tx:
            if t.category in ["Fixed Assets (PPE)", "Long-Term Loans"]:
                continue
            sort_key = t.created_at.strftime("%Y-%m")
            if t.transaction_type == "income":
                trend_map[sort_key]["income"] += float(t.amount)
            elif t.transaction_type in ["expense", "purchase", "operational"]:
                trend_map[sort_key]["expenses"] += float(t.amount)

        if not trend_map:
            current_sort = datetime.now(timezone.utc).strftime("%Y-%m")
            trend_map[current_sort] = {"income": 0.0, "expenses": 0.0}

        monthly_trend = []
        for sk in sorted(trend_map.keys()):
            dt = datetime.strptime(sk, "%Y-%m")
            month_label = dt.strftime("%b %Y")
            monthly_trend.append(MonthlyDataPoint(
                month=month_label,
                income=round(trend_map[sk]["income"], 3),
                expenses=round(trend_map[sk]["expenses"], 3)
            ))

        return FinancialSummaryResponse(
            gross_revenue=money_float(gross_revenue),
            net_profit=money_float(npat),
            profit_margin=round(net_profit_margin, 2),
            gross_profit=money_float(gross_profit),
            gross_margin=round(gross_margin, 2),
            ebitda=money_float(ebitda),
            npat=money_float(npat),
            net_profit_margin=round(net_profit_margin, 2),
            current_ratio=round(current_ratio, 2),
            quick_ratio=round(quick_ratio, 2),
            operating_cash_flow_ratio=round(operating_cash_flow_ratio, 2),
            expense_breakdown=ExpenseBreakdown(
                cogs=money_float(cogs),
                operating_expenses=money_float(operating_expenses)
            ),
            cash_flow=CashFlowMetrics(
                cash_position=money_float(cash_position),
                burn_rate=money_float(burn_rate),
                runway=round(runway, 1)
            ),
            currency=business.currency,
            monthly_trend=monthly_trend,
            explanation=explanation
        )

