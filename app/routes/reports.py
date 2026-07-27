from fastapi import APIRouter, Depends, Query, HTTPException, status
from fastapi.responses import HTMLResponse, StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import func, extract
import csv
import io
from datetime import datetime

from app.database.connection import get_db
from app.models.transaction import Transaction
from app.utils.security import get_current_business
from app.models.business import Business
from app.services.vat_math import to_decimal

router = APIRouter(prefix="/reports", tags=["Reports"])

@router.get("/print", response_class=HTMLResponse)
def print_report(
    year: int = Query(default=datetime.utcnow().year, description="Year for the financial report"),
    framework: str = Query(default="IFRS", description="Accounting framework (IFRS or GAAP)"),
    statements: str = Query(default="all", description="Comma-separated statements to include"),
    db: Session = Depends(get_db),
    current_business: Business = Depends(get_current_business)
):
    """
    Returns a printable formal set of Financial Statements complying with IFRS & GAAP.
    """
    # Parse requested statements
    statement_set = {s.strip().lower() for s in statements.split(",")} if statements != "all" else {"income", "balance", "retained_earnings", "cash_flow", "notes", "ledger"}

    # 1. Fetch all transactions up to the end of the selected year
    all_transactions = db.query(Transaction).filter(
        Transaction.business_id == current_business.id,
        extract('year', Transaction.created_at) <= year
    ).order_by(Transaction.created_at.asc()).all()

    # Split between selected year and prior years
    transactions_current = [t for t in all_transactions if t.created_at.year == year]
    transactions_prior = [t for t in all_transactions if t.created_at.year < year]

    currency = current_business.currency
    country = current_business.country
    # starting_cash is stored as a Float column while transaction amounts are
    # Numeric(12,3) (Decimal in Python) — normalize to Decimal here so every
    # calculation below can mix the two without TypeError: float + Decimal.
    share_capital = to_decimal(current_business.starting_cash)

    # 2. INCOME STATEMENT CALCULATIONS (Current Year)
    revenue = sum(t.amount for t in transactions_current if t.transaction_type == "income" and t.category != "Long-Term Loans")
    cogs = sum(t.amount for t in transactions_current if (t.transaction_type == "purchase" or t.category == "COGS") and t.category not in ["Fixed Assets (PPE)", "Long-Term Loans"])
    gross_profit = revenue - cogs

    # Group Opex by Category (excluding COGS, PPE, and Loans)
    opex_categories = {}
    for t in transactions_current:
        if t.transaction_type in ["expense", "operational"] and t.category not in ["COGS", "Fixed Assets (PPE)", "Long-Term Loans"]:
            opex_categories[t.category] = opex_categories.get(t.category, to_decimal(0)) + t.amount
    
    total_opex = sum(opex_categories.values())
    operating_income = gross_profit - total_opex
    net_income = operating_income

    # 3. RETAINED EARNINGS CALCULATIONS
    # Prior cumulative net income (excluding PPE and Loans from P&L items)
    prior_income = sum(t.amount for t in transactions_prior if t.transaction_type == "income" and t.category != "Long-Term Loans")
    prior_cogs = sum(t.amount for t in transactions_prior if (t.transaction_type == "purchase" or t.category == "COGS") and t.category not in ["Fixed Assets (PPE)", "Long-Term Loans"])
    prior_opex = sum(t.amount for t in transactions_prior if t.transaction_type in ["expense", "operational"] and t.category not in ["COGS", "Fixed Assets (PPE)", "Long-Term Loans"])
    prior_net_income = prior_income - (prior_cogs + prior_opex)

    beginning_retained_earnings = prior_net_income
    ending_retained_earnings = beginning_retained_earnings + net_income

    # 4. BALANCE SHEET CALCULATIONS (Cumulative up to selected year)
    cum_paid_income = sum(t.amount for t in all_transactions if t.transaction_type == "income" and t.status == "Paid")
    cum_paid_expense = sum(t.amount for t in all_transactions if t.transaction_type in ["expense", "purchase", "operational"] and t.status == "Paid")
    
    # Ending Cash
    ending_cash = share_capital + cum_paid_income - cum_paid_expense

    # Accounts Receivable & Accounts Payable
    accounts_receivable = sum(t.amount for t in all_transactions if t.transaction_type == "income" and t.status == "Pending")
    accounts_payable = sum(t.amount for t in all_transactions if t.transaction_type in ["expense", "purchase", "operational"] and t.status == "Pending")

    # Property, Plant & Equipment (Fixed Assets)
    fixed_assets = sum(t.amount for t in all_transactions if t.category == "Fixed Assets (PPE)")

    # Long-Term Loans (Liabilities)
    loan_inflow = sum(t.amount for t in all_transactions if t.category == "Long-Term Loans" and t.transaction_type == "income")
    loan_outflow = sum(t.amount for t in all_transactions if t.category == "Long-Term Loans" and t.transaction_type in ["expense", "purchase", "operational"])
    long_term_loans = loan_inflow - loan_outflow

    total_assets = ending_cash + accounts_receivable + fixed_assets
    total_current_liabilities = accounts_payable
    total_liabilities = total_current_liabilities + long_term_loans
    total_equity = share_capital + ending_retained_earnings
    total_liabilities_and_equity = total_liabilities + total_equity

    # 5. CASH FLOW STATEMENT CALCULATIONS (Direct Method - Current Year)
    # Operating Activities (excluding fixed assets & loans)
    curr_paid_income = sum(t.amount for t in transactions_current if t.transaction_type == "income" and t.status == "Paid" and t.category != "Long-Term Loans")
    curr_paid_expense = sum(t.amount for t in transactions_current if t.transaction_type in ["expense", "purchase", "operational"] and t.status == "Paid" and t.category not in ["Fixed Assets (PPE)", "Long-Term Loans"])
    cash_receipts = curr_paid_income
    cash_payments = curr_paid_expense
    net_cash_operating = cash_receipts - cash_payments

    # Investing Activities
    curr_paid_fixed_assets = sum(t.amount for t in transactions_current if t.category == "Fixed Assets (PPE)" and t.status == "Paid")
    net_cash_investing = -curr_paid_fixed_assets

    # Financing Activities
    curr_loan_inflow = sum(t.amount for t in transactions_current if t.category == "Long-Term Loans" and t.transaction_type == "income" and t.status == "Paid")
    curr_loan_outflow = sum(t.amount for t in transactions_current if t.category == "Long-Term Loans" and t.transaction_type in ["expense", "purchase", "operational" ] and t.status == "Paid")
    
    is_first_year = len(transactions_prior) == 0
    capital_contribution = share_capital if is_first_year else to_decimal(0)
    net_cash_financing = capital_contribution + curr_loan_inflow - curr_loan_outflow

    net_change_in_cash = net_cash_operating + net_cash_investing + net_cash_financing
    beginning_cash = to_decimal(0) if is_first_year else (share_capital + sum(t.amount for t in transactions_prior if t.transaction_type == "income" and t.status == "Paid") - sum(t.amount for t in transactions_prior if t.transaction_type in ["expense", "purchase", "operational"] and t.status == "Paid"))
    
    ending_cash_statement = beginning_cash + net_change_in_cash

    # Format helpers
    def fmt(v): return f"{v:,.3f}"

    # Build category list HTML
    opex_rows = ""
    if opex_categories:
        for cat, val in sorted(opex_categories.items()):
            opex_rows += f"""
            <div class="row">
                <span class="indented">{cat}</span>
                <span class="val">({fmt(val)})</span>
            </div>"""
    else:
        opex_rows = """
        <div class="row">
            <span class="indented">No operating expenses recorded</span>
            <span class="val">0.000</span>
        </div>"""

    # Build Transaction Ledger schedule
    ledger_rows = ""
    for t in transactions_current:
        type_color = {"income": "#0f766e", "expense": "#ea580c", "purchase": "#2563eb", "operational": "#d97706"}.get(t.transaction_type, "#888")
        ledger_rows += f"""
        <tr>
            <td>{t.created_at.strftime('%d %b %Y')}</td>
            <td><strong>{t.title}</strong><br><small style="color:var(--text-secondary)">{t.partner_name}</small></td>
            <td>{t.reference_number or 'â€”'}</td>
            <td>{t.category}</td>
            <td style="color:{type_color}; font-weight:600; text-transform:capitalize">{t.transaction_type}</td>
            <td style="text-align:right">{fmt(t.amount)} {currency}</td>
            <td>{t.payment_method}</td>
            <td style="color:{'#0f766e' if t.status=='Paid' else '#d97706'}; font-weight:600">{t.status}</td>
            <td style="text-align:center">{'âœ“' if t.invoice_attached else 'âœ—'}</td>
        </tr>"""

    # Dynamic framework labels
    is_gaap = framework.upper() == "GAAP"
    
    framework_subtext = "Prepared in accordance with US GAAP Framework" if is_gaap else "Prepared in accordance with IFRS Framework"
    
    income_title = "Income Statement" if is_gaap else "Statement of Profit or Loss and Other Comprehensive Income"
    income_subtitle = "(Statement of Operations)" if is_gaap else "(Statement of Comprehensive Income according to IAS 1)"
    
    retained_earnings_title = "Statement of Retained Earnings" if is_gaap else "Statement of Changes in Equity"
    retained_earnings_subtitle = "(Retained Earnings Segment)" if is_gaap else "(Statement of Changes in Equity Segment)"
    
    balance_sheet_title = "Balance Sheet" if is_gaap else "Statement of Financial Position"
    balance_sheet_subtitle = "(Statement of Financial Position)" if is_gaap else "(Statement of Financial Position according to IAS 1)"
    
    cash_flow_title = "Statement of Cash Flows" if is_gaap else "Statement of Cash Flows"
    cash_flow_subtitle = "(Direct Method)" if is_gaap else "(Direct Method according to IAS 7)"
    
    notes_title = "Notes to the Financial Statements"
    notes_subtitle = f"For the year ended 31 December {year}"
    
    notes_standard_compliance = (
        "These financial statements have been prepared in accordance with United States Generally Accepted Accounting Principles (US GAAP)."
        if is_gaap else
        "These financial statements have been prepared in accordance with International Financial Reporting Standards (IFRS) as issued by the International Accounting Standards Board (IASB) and standard regional frameworks."
    )

    # Page footer HTML
    page_footer = f"""
        <div class="footer">
            <span>Prepared on FinBee AI Platform â€” Confidential</span>
            <span>Entity: {current_business.name} | {country} | Presentation: {currency}</span>
        </div>
    """

    # 1. Income Statement Section
    income_html = f"""
        <!-- 1. INCOME STATEMENT -->
        <div class="statement-page page-break">
            <div class="statement-content">
                <div class="statement-title">{income_title}</div>
                <div class="statement-subtitle">{income_subtitle}</div>
                
                <div class="row">
                    <strong>Revenue (Sales / Services)</strong>
                    <span class="val">{fmt(revenue)}</span>
                </div>
                <div class="row">
                    <span class="indented">Less: Cost of Goods Sold (COGS)</span>
                    <span class="val">({fmt(cogs)})</span>
                </div>
                <div class="row total">
                    <strong>Gross Profit</strong>
                    <span class="val">{fmt(gross_profit)}</span>
                </div>
                
                <div class="row subheader">
                    <span>Operating Expenses (SGA)</span>
                    <span></span>
                </div>
                {opex_rows}
                <div class="row total">
                    <span class="indented">Total Operating Expenses</span>
                    <span class="val">({fmt(total_opex)})</span>
                </div>
                
                <div class="row grand-total">
                    <strong>Net Income / Profit for the Year</strong>
                    <span class="val">{fmt(net_income)} {currency}</span>
                </div>
            </div>
            {page_footer}
        </div>
    """ if "income" in statement_set else ""

    # 2. Retained Earnings Section
    retained_earnings_html = f"""
        <!-- 2. RETAINED EARNINGS -->
        <div class="statement-page page-break">
            <div class="statement-content">
                <div class="statement-title">{retained_earnings_title}</div>
                <div class="statement-subtitle">{retained_earnings_subtitle}</div>
                
                <div class="row">
                    <span>Retained Earnings at Beginning of Year (1 Jan)</span>
                    <span class="val">{fmt(beginning_retained_earnings)}</span>
                </div>
                <div class="row">
                    <span class="indented">Add: Net Income for the Year</span>
                    <span class="val">{fmt(net_income)}</span>
                </div>
                <div class="row">
                    <span class="indented">Less: Dividends Paid / Owner Drawings</span>
                    <span class="val">(0.000)</span>
                </div>
                <div class="row grand-total">
                    <strong>Retained Earnings at End of Year (31 Dec)</strong>
                    <span class="val">{fmt(ending_retained_earnings)} {currency}</span>
                </div>
            </div>
            {page_footer}
        </div>
    """ if "retained_earnings" in statement_set else ""

    # 3. Balance Sheet Section
    balance_sheet_html = f"""
        <!-- 3. BALANCE SHEET -->
        <div class="statement-page page-break">
            <div class="statement-content">
                <div class="statement-title">{balance_sheet_title}</div>
                <div class="statement-subtitle">{balance_sheet_subtitle}</div>
                
                <div class="row subheader">
                    <span>ASSETS (Current)</span>
                    <span></span>
                </div>
                <div class="row">
                    <span class="indented">Cash and Cash Equivalents</span>
                    <span class="val">{fmt(ending_cash)}</span>
                </div>
                <div class="row">
                    <span class="indented">Accounts Receivable</span>
                    <span class="val">{fmt(accounts_receivable)}</span>
                </div>
                
                <div class="row subheader">
                    <span>ASSETS (Non-Current)</span>
                    <span></span>
                </div>
                <div class="row">
                    <span class="indented">Property, Plant &amp; Equipment (Fixed Assets)</span>
                    <span class="val">{fmt(fixed_assets)}</span>
                </div>
                
                <div class="row grand-total">
                    <strong>TOTAL ASSETS</strong>
                    <span class="val">{fmt(total_assets)} {currency}</span>
                </div>
                
                <div class="row subheader">
                    <span>LIABILITIES (Current)</span>
                    <span></span>
                </div>
                <div class="row">
                    <span class="indented">Accounts Payable</span>
                    <span class="val">{fmt(accounts_payable)}</span>
                </div>
                <div class="row total">
                    <span class="indented">Total Current Liabilities</span>
                    <span class="val">{fmt(total_current_liabilities)}</span>
                </div>
                
                <div class="row subheader">
                    <span>LIABILITIES (Non-Current)</span>
                    <span></span>
                </div>
                <div class="row">
                    <span class="indented">Long-Term Loans &amp; Borrowings</span>
                    <span class="val">{fmt(long_term_loans)}</span>
                </div>
                <div class="row total">
                    <span class="indented">Total Liabilities</span>
                    <span class="val">{fmt(total_liabilities)}</span>
                </div>
                
                <div class="row subheader">
                    <span>SHAREHOLDERS' EQUITY</span>
                    <span></span>
                </div>
                <div class="row">
                    <span class="indented">Share Capital (Initial Contribution)</span>
                    <span class="val">{fmt(share_capital)}</span>
                </div>
                <div class="row">
                    <span class="indented">Retained Earnings</span>
                    <span class="val">{fmt(ending_retained_earnings)}</span>
                </div>
                <div class="row total">
                    <span class="indented">Total Shareholders' Equity</span>
                    <span class="val">{fmt(total_equity)}</span>
                </div>
                
                <div class="row grand-total">
                    <strong>TOTAL LIABILITIES &amp; EQUITY</strong>
                    <span class="val">{fmt(total_liabilities_and_equity)} {currency}</span>
                </div>
            </div>
            {page_footer}
        </div>
    """ if "balance" in statement_set else ""

    # 4. Cash Flow Section
    cash_flow_html = f"""
        <!-- 4. CASH FLOW STATEMENT -->
        <div class="statement-page page-break">
            <div class="statement-content">
                <div class="statement-title">{cash_flow_title}</div>
                <div class="statement-subtitle">{cash_flow_subtitle}</div>
                
                <div class="row subheader">
                    <span>Cash Flows from Operating Activities</span>
                    <span></span>
                </div>
                <div class="row">
                    <span class="indented">Cash Receipts from Customers (Inflows)</span>
                    <span class="val">{fmt(cash_receipts)}</span>
                </div>
                <div class="row">
                    <span class="indented">Cash Payments to Suppliers &amp; Opex (Outflows)</span>
                    <span class="val">({fmt(cash_payments)})</span>
                </div>
                <div class="row total">
                    <span>Net Cash generated from Operating Activities</span>
                    <span class="val">{fmt(net_cash_operating)}</span>
                </div>
                
                <div class="row subheader">
                    <span>Cash Flows from Investing Activities</span>
                    <span></span>
                </div>
                <div class="row">
                    <span class="indented">Purchase of Property, Plant &amp; Equipment</span>
                    <span class="val">({fmt(curr_paid_fixed_assets)})</span>
                </div>
                <div class="row total">
                    <span>Net Cash from Investing Activities</span>
                    <span class="val">({fmt(curr_paid_fixed_assets)})</span>
                </div>
                
                <div class="row subheader">
                    <span>Cash Flows from Financing Activities</span>
                    <span></span>
                </div>
                <div class="row">
                    <span class="indented">Owner Capital Contribution</span>
                    <span class="val">{fmt(capital_contribution)}</span>
                </div>
                <div class="row">
                    <span class="indented">Proceeds from Long-Term Loans</span>
                    <span class="val">{fmt(curr_loan_inflow)}</span>
                </div>
                <div class="row">
                    <span class="indented">Repayment of Long-Term Loans</span>
                    <span class="val">({fmt(curr_loan_outflow)})</span>
                </div>
                <div class="row total">
                    <span>Net Cash from Financing Activities</span>
                    <span class="val">{fmt(net_cash_financing)}</span>
                </div>
                
                <div class="row" style="margin-top:1.5rem; font-weight:700">
                    <span>Net Increase / (Decrease) in Cash &amp; Cash Equivalents</span>
                    <span class="val">{fmt(net_change_in_cash)}</span>
                </div>
                <div class="row">
                    <span>Cash &amp; Cash Equivalents at Beginning of Year</span>
                    <span class="val">{fmt(beginning_cash)}</span>
                </div>
                <div class="row grand-total">
                    <strong>Cash &amp; Cash Equivalents at End of Year (31 Dec)</strong>
                    <span class="val">{fmt(ending_cash_statement)} {currency}</span>
                </div>
            </div>
            {page_footer}
        </div>
    """ if "cash_flow" in statement_set else ""

    # 5. Notes Section
    notes_html = f"""
        <!-- 5. NOTES TO THE FINANCIAL STATEMENTS -->
        <div class="statement-page page-break">
            <div class="statement-content">
                <div class="statement-title">{notes_title}</div>
                <div class="statement-subtitle">{notes_subtitle}</div>
                <div class="notes-text">
                    <p><strong>Note 1: Basis of Preparation and Statement of Compliance</strong><br>
                    {notes_standard_compliance} They represent a fair presentation of the transactions recorded in the FinBee platform. The statements are prepared under the historical cost convention and the accrual accounting method (except for the Statement of Cash Flows which uses the Direct cash method).</p>
                    
                    <p><strong>Note 2: Summary of Significant Accounting Policies</strong><br>
                    <strong>Revenue Recognition:</strong> Revenue is recognized when the transaction status is cleared or recorded, representing the transfer of goods or services to customers. Accounts receivable represent uncollected revenues.<br>
                    <strong>Expenses:</strong> Operating expenses are recognized in the period they occur. Accounts payable represent unpaid vendor liabilities.<br>
                    <strong>Property, Plant &amp; Equipment:</strong> Fixed assets are capitalized at acquisition cost and reported on the Balance Sheet. Depreciation is assessed annually.<br>
                    <strong>Long-Term Debt:</strong> Borrowed funds are recognized as non-current liabilities upon receipt of proceeds, and repayments directly reduce the outstanding principal.</p>
                    
                    <p><strong>Note 3: Corporate Tax</strong><br>
                    The platform applies the configured corporate tax rule at 5% of positive profit for management reporting. Tax payable is calculated globally from profit, not from per-transaction line items.</p>
                </div>
            </div>
            {page_footer}
        </div>
    """ if "notes" in statement_set else ""

    # 6. Ledger Appendix Section
    ledger_html = f"""
        <!-- 6. TRANSACTION LEDGER SCHEDULE -->
        <div class="statement-page page-break" style="max-width: 100%;">
            <div class="statement-content">
                <div class="statement-title">Ledger Schedule (Appendix A)</div>
                <div class="statement-subtitle">Full transaction listing for Fiscal Year {year}</div>
                
                <table class="ledger-table">
                    <thead>
                        <tr>
                            <th>Date</th>
                            <th>Description / Partner</th>
                            <th>Reference #</th>
                            <th>Category</th>
                            <th>Type</th>
                            <th style="text-align:right">Amount</th>
                            <th>Method</th>
                            <th>Status</th>
                            <th style="text-align:center">Invoice</th>
                        </tr>
                    </thead>
                    <tbody>
                        {ledger_rows if transactions_current else f'<tr><td colspan="9" style="text-align:center; padding:2rem; color:#aaa; font-style:italic">No transaction records found for {year}.</td></tr>'}
                    </tbody>
                </table>
            </div>
            {page_footer}
        </div>
    """ if "ledger" in statement_set else ""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Financial Statements {year} â€” {current_business.name}</title>
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700;800&family=Playfair+Display:ital,wght@0,400;0,600;0,700;1,400&display=swap');
        
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
            font-family: 'Outfit', -apple-system, sans-serif;
            color: #2e261d;
            background: #ece9e2;
            padding: 3rem 1.5rem;
            line-height: 1.5;
            display: flex;
            flex-direction: column;
            align-items: center;
        }}
        .print-btn-container {{
            width: 100%;
            max-width: 800px;
            margin: 0 auto 2rem auto;
            display: flex;
            justify-content: flex-end;
        }}
        .print-btn {{
            background: #7c3aed;
            color: #fff;
            border: none;
            padding: 0.6rem 1.25rem;
            border-radius: 8px;
            cursor: pointer;
            font-size: 0.9rem;
            font-weight: 600;
            box-shadow: 0 4px 12px rgba(124,58,237,0.15);
            transition: all 0.2s ease;
        }}
        .print-btn:hover {{
            background: #6d28d9;
            transform: translateY(-1px);
        }}
        .report-cover, .statement-page {{
            width: 100%;
            max-width: 800px;
            background: #ffffff;
            border: 1px solid #ede8df;
            border-radius: 16px;
            padding: 3.5rem;
            box-shadow: 0 10px 30px rgba(90, 80, 70, 0.05);
            margin-bottom: 2.5rem;
            position: relative;
            min-height: 1050px;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
        }}
        .cover-content, .statement-content {{
            flex-grow: 1;
            width: 100%;
        }}
        .cover-header {{
            text-align: center;
            border-bottom: 2px solid #2e261d;
            padding-bottom: 1.5rem;
            margin-bottom: 3rem;
        }}
        .cover-header h1 {{
            font-family: 'Playfair Display', serif;
            font-size: 2.2rem;
            font-weight: 700;
            color: #2e261d;
        }}
        .cover-header p {{
            font-size: 0.9rem;
            color: #6e6354;
            margin-top: 0.4rem;
            text-transform: uppercase;
            letter-spacing: 1.5px;
        }}
        .meta-grid {{
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 1.5rem;
            margin-bottom: 3rem;
            font-size: 0.85rem;
            color: #6e6354;
            border-bottom: 1px solid #ede8df;
            padding-bottom: 1.5rem;
        }}
        .meta-item strong {{
            color: #2e261d;
            display: block;
            font-size: 0.95rem;
            margin-bottom: 0.2rem;
        }}
        
        .statement-section {{
            margin-bottom: 3.5rem;
        }}
        .statement-title {{
            font-size: 1.1rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 1px;
            color: #2e261d;
            border-bottom: 1.5px solid #2e261d;
            padding-bottom: 0.5rem;
            margin-bottom: 1.25rem;
        }}
        .statement-subtitle {{
            font-size: 0.82rem;
            font-style: italic;
            color: #6e6354;
            margin-top: -1rem;
            margin-bottom: 1.5rem;
        }}
        
        /* Table Layouts */
        .row {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 0.55rem 0.25rem;
            font-size: 0.9rem;
            border-bottom: 1px solid #f5f2eb;
        }}
        .row.subheader {{
            font-weight: 600;
            font-size: 0.95rem;
            border-bottom: 1px solid #2e261d;
            margin-top: 0.75rem;
        }}
        .row.total {{
            font-weight: 700;
            border-bottom: 1px solid #2e261d;
        }}
        .row.grand-total {{
            font-weight: 700;
            font-size: 0.95rem;
            border-bottom: 4px double #2e261d;
            padding-bottom: 0.4rem;
        }}
        .row span.indented {{
            padding-left: 1.5rem;
            color: #6e6354;
        }}
        .row span.val {{
            font-variant-numeric: tabular-nums;
        }}
        
        .notes-text {{
            font-size: 0.85rem;
            color: #6e6354;
            line-height: 1.6;
        }}
        .notes-text p {{
            margin-bottom: 0.75rem;
        }}
        .notes-text ul {{
            margin-left: 1.5rem;
            margin-bottom: 1rem;
        }}
        
        /* Table Ledger Schedule */
        .ledger-table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 0.78rem;
            margin-top: 1rem;
        }}
        .ledger-table th {{
            background: #2e261d;
            color: #fff;
            padding: 0.6rem 0.75rem;
            text-align: left;
            font-weight: 600;
            text-transform: uppercase;
            font-size: 0.7rem;
            letter-spacing: 0.5px;
        }}
        .ledger-table td {{
            padding: 0.55rem 0.75rem;
            border-bottom: 1px solid #ede8df;
            vertical-align: middle;
        }}
        .ledger-table tbody tr:nth-child(even) {{
            background: #fafaf8;
        }}
        
        .footer {{
            margin-top: 3.5rem;
            padding-top: 1.5rem;
            border-top: 1px solid #ede8df;
            font-size: 0.75rem;
            color: #9e9587;
            display: flex;
            justify-content: space-between;
        }}

        @media print {{
            body {{ padding: 0; background: #fff; display: block; }}
            .print-btn-container {{ display: none !important; }}
            .report-cover, .statement-page {{ border: none; padding: 0; box-shadow: none; margin-bottom: 0; min-height: 0; border-radius: 0; display: block; }}
            .page-break {{ page-break-before: always; }}
        }}
    </style>
</head>
<body>
    <!-- FinBee Financial Report -->
    <!-- Annual Financial Report -->

    <div class="print-btn-container">
        <button class="print-btn" onclick="window.print()">ðŸ–¨ Print Financial Statements / Save PDF</button>
    </div>

    <div class="report-cover">
        <div class="cover-content">
            <!-- cover header -->
            <div class="cover-header">
                <h1>FINANCIAL STATEMENTS</h1>
                <p>{framework_subtext}</p>
            </div>

            <div class="meta-grid">
                <div class="meta-item">
                    <strong>Reporting Entity</strong>
                    {current_business.name}
                </div>
                <div class="meta-item">
                    <strong>Reporting Period</strong>
                    1 Jan {year} â€” 31 Dec {year}
                </div>
                <div class="meta-item">
                    <strong>Reporting Currency</strong>
                    {currency} (Presentation Currency)
                </div>
            </div>
        </div>
        {page_footer}
    </div>

    {income_html}
    {retained_earnings_html}
    {balance_sheet_html}
    {cash_flow_html}
    {notes_html}
    {ledger_html}

</body>
</html>"""
    return HTMLResponse(content=html)


@router.get("/csv")
def download_ledger_csv(
    year: int = Query(default=datetime.utcnow().year, description="Year for the export"),
    db: Session = Depends(get_db),
    current_business: Business = Depends(get_current_business)
):
    """
    Downloads the entire general ledger for the selected year as a CSV file.
    """
    transactions = db.query(Transaction).filter(
        Transaction.business_id == current_business.id,
        extract('year', Transaction.created_at) == year
    ).order_by(Transaction.created_at.asc()).all()

    output = io.StringIO()
    writer = csv.writer(output)

    # Write headers
    writer.writerow([
        "Date", "Title", "Partner/Vendor", "Reference #", 
        "Category", "Type", "Amount",
        "Payment Method", "Status", "Invoice Attached"
    ])

    for t in transactions:
        writer.writerow([
            t.created_at.strftime('%Y-%m-%d'),
            t.title,
            t.partner_name,
            t.reference_number or "",
            t.category,
            t.transaction_type,
            f"{t.amount:.3f}",
            t.payment_method,
            t.status,
            "Yes" if t.invoice_attached else "No"
        ])

    output.seek(0)
    response = StreamingResponse(iter([output.getvalue()]), media_type="text/csv")
    response.headers["Content-Disposition"] = f"attachment; filename=FinBee_Ledger_{current_business.name.replace(' ', '_')}_{year}.csv"
    return response