from fastapi import APIRouter, Depends, Query, HTTPException, status
from fastapi.responses import HTMLResponse, StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import func, extract
import csv
import io
from datetime import datetime

from app.database.connection import get_db
from app.models.transaction import Transaction
from app.services.summary_service import SummaryService
from app.services.tax_service import TaxService
from app.utils.security import get_current_user, get_current_business
from app.models.user import User
from app.models.business import Business
from app.constants.vat import GCC_TAX_PROFILES

router = APIRouter(prefix="/reports", tags=["Reports"])

@router.get("/print", response_class=HTMLResponse)
def print_report(
    year: int = Query(default=datetime.utcnow().year, description="Year for the financial report"),
    db: Session = Depends(get_db),
    current_business: Business = Depends(get_current_business)
):
    """
    Returns a printable annual report HTML. Scoped strictly to business_id.
    """
    transactions = db.query(Transaction).filter(
        Transaction.business_id == current_business.id,
        extract('year', Transaction.created_at) == year
    ).order_by(Transaction.created_at.asc()).all()

    total_income = sum(t.amount for t in transactions if t.transaction_type == "income")
    total_cogs = sum(t.amount for t in transactions if t.transaction_type == "purchase" or t.category == "COGS")
    total_opex = sum(t.amount for t in transactions if t.transaction_type in ["expense", "operational"] and t.category != "COGS")
    total_vat_output = sum(t.vat_amount for t in transactions if t.transaction_type == "income" and t.vat_applicable)
    total_vat_input = sum(t.vat_amount for t in transactions if t.transaction_type in ["expense", "purchase", "operational"] and t.vat_applicable)
    net_profit = total_income - (total_cogs + total_opex)
    profit_margin = (net_profit / total_income * 100) if total_income > 0 else 0
    net_vat = total_vat_output - total_vat_input

    currency = current_business.currency
    country = current_business.country
    profile = GCC_TAX_PROFILES.get(country, {})
    vat_rate_pct = int(profile.get("rate", 0.05) * 100)

    def fmt(v): return f"{v:,.3f}"

    rows_html = ""
    for t in transactions:
        type_color = {"income": "#10b981", "expense": "#f97316", "purchase": "#3b82f6", "operational": "#f59e0b"}.get(t.transaction_type, "#888")
        rows_html += f"""
        <tr>
            <td>{t.created_at.strftime('%d %b %Y')}</td>
            <td><strong>{t.title}</strong><br><small style="color:#666">{t.partner_name}</small></td>
            <td>{t.reference_number or '—'}</td>
            <td>{t.category}</td>
            <td style="color:{type_color}; font-weight:600; text-transform:capitalize">{t.transaction_type}</td>
            <td style="text-align:right">{fmt(t.amount)} {currency}</td>
            <td style="text-align:right">{'—' if not t.vat_applicable else fmt(t.vat_amount) + ' ' + currency}</td>
            <td>{t.payment_method}</td>
            <td style="color:{'#10b981' if t.status=='Paid' else '#f59e0b'}; font-weight:600">{t.status}</td>
            <td>{'✓' if t.invoice_attached else '✗'}</td>
        </tr>"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>FinSmart Financial Report {year} — {current_business.name}</title>
    <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{ font-family: 'Segoe UI', Arial, sans-serif; color: #1e293b; background: #fcfbfa; padding: 2rem; }}
        .report-header {{ display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 2rem; padding-bottom: 1.5rem; border-bottom: 3px solid #7c3aed; }}
        .brand {{ font-size: 2rem; font-weight: 800; color: #7c3aed; }}
        .brand span {{ font-size: 0.9rem; font-weight: 400; color: #888; display: block; }}
        .report-title {{ text-align: right; }}
        .report-title h2 {{ font-size: 1.3rem; font-weight: 700; }}
        .report-title p {{ color: #888; font-size: 0.85rem; }}
        .kpi-row {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 1rem; margin-bottom: 2rem; }}
        .kpi {{ background: #ffffff; border-left: 4px solid #7c3aed; padding: 1rem 1.25rem; border-radius: 6px; box-shadow: 0 4px 6px rgba(0,0,0,0.02); }}
        .kpi label {{ font-size: 0.75rem; text-transform: uppercase; color: #888; letter-spacing: 0.5px; }}
        .kpi .value {{ font-size: 1.3rem; font-weight: 700; color: #1e293b; margin-top: 0.25rem; }}
        .kpi.profit .value {{ color: {'#10b981' if net_profit >= 0 else '#f97316'}; }}
        .kpi.vat .value {{ color: {'#f97316' if net_vat > 0 else '#10b981'}; }}
        .section-title {{ font-size: 1rem; font-weight: 700; color: #7c3aed; margin-bottom: 0.75rem; margin-top: 1.5rem; text-transform: uppercase; letter-spacing: 0.5px; }}
        table {{ width: 100%; border-collapse: collapse; font-size: 0.8rem; background: #ffffff; box-shadow: 0 4px 6px rgba(0,0,0,0.02); }}
        thead th {{ background: #7c3aed; color: #fff; padding: 0.6rem 0.75rem; text-align: left; font-weight: 600; }}
        tbody tr:nth-child(even) {{ background: #fcfaf7; }}
        tbody td {{ padding: 0.55rem 0.75rem; border-bottom: 1px solid #ede9fe; vertical-align: top; }}
        .footer {{ margin-top: 2rem; padding-top: 1rem; border-top: 1px solid #ede9fe; font-size: 0.75rem; color: #888; display: flex; justify-content: space-between; }}
        .no-data {{ text-align: center; padding: 2rem; color: #aaa; font-style: italic; }}
        @media print {{
            body {{ padding: 0.5rem; background: #fff; }}
            .print-btn {{ display: none !important; }}
        }}
    </style>
</head>
<body>
    <div class="report-header">
        <div>
            <div class="brand">FinSmart <span>AI Financial Platform</span></div>
            <p style="margin-top:0.5rem; color:#888; font-size:0.85rem">
                {current_business.name} &nbsp;|&nbsp; {country} &nbsp;|&nbsp; {currency} &nbsp;|&nbsp; VAT {vat_rate_pct}%
            </p>
        </div>
        <div class="report-title">
            <h2>Annual Financial Report</h2>
            <p>Fiscal Year: {year}</p>
            <p>Generated: {datetime.utcnow().strftime('%d %B %Y')}</p>
            <button class="print-btn" onclick="window.print()" style="margin-top:0.75rem; background:#7c3aed; color:#fff; border:none; padding:0.5rem 1rem; border-radius:6px; cursor:pointer; font-size:0.85rem; font-weight:600;">🖨 Print / Save PDF</button>
        </div>
    </div>

    <div class="kpi-row">
        <div class="kpi">
            <label>Gross Revenue</label>
            <div class="value">{fmt(total_income)} {currency}</div>
        </div>
        <div class="kpi profit">
            <label>Net Profit / Loss</label>
            <div class="value">{fmt(net_profit)} {currency}</div>
        </div>
        <div class="kpi">
            <label>Profit Margin</label>
            <div class="value">{profit_margin:.1f}%</div>
        </div>
        <div class="kpi vat">
            <label>Net VAT Payable</label>
            <div class="value">{fmt(net_vat)} {currency}</div>
        </div>
    </div>

    <div class="kpi-row" style="grid-template-columns: repeat(3,1fr)">
        <div class="kpi">
            <label>Total COGS</label>
            <div class="value">{fmt(total_cogs)} {currency}</div>
        </div>
        <div class="kpi">
            <label>Total Operating Expenses</label>
            <div class="value">{fmt(total_opex)} {currency}</div>
        </div>
        <div class="kpi">
            <label>Total Transactions</label>
            <div class="value">{len(transactions)}</div>
        </div>
    </div>

    <div class="section-title">📋 Full Transaction Ledger — {year}</div>
    <table>
        <thead>
            <tr>
                <th>Date</th>
                <th>Description / Partner</th>
                <th>Reference #</th>
                <th>Category</th>
                <th>Type</th>
                <th style="text-align:right">Amount ({currency})</th>
                <th style="text-align:right">VAT ({currency})</th>
                <th>Method</th>
                <th>Status</th>
                <th>Invoice</th>
            </tr>
        </thead>
        <tbody>
            {''.join([rows_html]) if transactions else '<tr><td colspan="10" class="no-data">No transactions recorded for ' + str(year) + '</td></tr>'}
        </tbody>
    </table>

    <div class="footer">
        <span>FinSmart AI Financial Platform &copy; {year} — Confidential</span>
        <span>Report generated for {current_business.name} | {country} | {vat_rate_pct}% VAT</span>
    </div>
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
        "Category", "Type", "Amount", "VAT Amount", 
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
            f"{t.vat_amount:.3f}" if t.vat_applicable else "0.000",
            t.payment_method,
            t.status,
            "Yes" if t.invoice_attached else "No"
        ])

    output.seek(0)
    response = StreamingResponse(iter([output.getvalue()]), media_type="text/csv")
    response.headers["Content-Disposition"] = f"attachment; filename=FinSmart_Ledger_{current_business.name.replace(' ', '_')}_{year}.csv"
    return response