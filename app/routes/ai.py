from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form, Query
from sqlalchemy.orm import Session
import csv
import io
from datetime import datetime
from typing import List

from app.database.connection import get_db
from app.models.user import User
from app.models.business import Business
from app.schemas.transaction_schema import TransactionResponse, TransactionCreate
from app.services.transaction_service import TransactionService
from app.utils.security import get_current_user, get_current_business
from app.services.tax_math import corporate_tax_payable, money_float, quantize_omr, to_decimal

# AI Services
from app.ai.nlp.nlp_service import NlpService
from app.ai.ocr.ocr_service import OcrService
from app.ai.forecasting.forecast_service import ForecastService
from app.ai.recommendations_service import RecommendationsService

router = APIRouter(prefix="/ai", tags=["AI Intelligence"])

@router.post("/voice-nlp")
def voice_nlp_parse(
    payload: dict,
    current_business: Business = Depends(get_current_business)
):
    """
    Parses speech transcripts or freeform text to create a draft transaction.
    """
    text = payload.get("text", "")
    if not text:
        raise HTTPException(status_code=400, detail="Text payload is empty.")
    
    parsed = NlpService.parse_voice_text(text, default_currency=current_business.currency)
    return parsed

@router.post("/ocr")
async def ocr_receipt_scan(
    file: UploadFile = File(...),
    current_business: Business = Depends(get_current_business)
):
    """
    Processes uploaded invoices/receipt files and extracts details.
    """
    content = await file.read()
    extracted = OcrService.scan_document(content, file.filename, default_currency=current_business.currency)
    return extracted

@router.get("/forecast")
def run_forecast_simulation(
    months: int = Query(default=12, ge=1, le=60),
    staff: float = Query(default=0.0),
    rent: float = Query(default=0.0),
    revenue: float = Query(default=0.0),
    marketing: float = Query(default=0.0),
    db: Session = Depends(get_db),
    current_business: Business = Depends(get_current_business)
):
    """
    Runs multi-month projections with dynamic What-If parameters.
    """
    forecast = ForecastService.generate_forecast(
        db=db,
        business=current_business,
        months_to_project=months,
        staff_change=staff,
        rent_pct=rent,
        revenue_growth_pct=revenue,
        marketing_change=marketing
    )
    return forecast

@router.get("/recommendations")
def get_insights_feed(
    db: Session = Depends(get_db),
    current_business: Business = Depends(get_current_business)
):
    """
    Returns the real-time financial advisor insights feed.
    """
    feed = RecommendationsService.generate_recommendations(db, current_business)
    return feed

@router.post("/import", status_code=status.HTTP_201_CREATED)
async def import_historical_data_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    current_business: Business = Depends(get_current_business)
):
    """
    Uploads a bank statement or accounting CSV file and batch-imports transactions.
    Supports columns: Date, Title/Description, Amount, Type (income/expense), Partner, Category.
    """
    if file.filename.split(".")[-1].lower() != "csv":
        raise HTTPException(status_code=400, detail="Only CSV statement uploads are supported.")

    content = await file.read()
    csv_text = content.decode("utf-8", errors="ignore")
    reader = csv.reader(io.StringIO(csv_text))
    
    headers = [h.strip().lower() for h in next(reader, [])]
    
    # Locate column indices
    col_date = -1
    col_title = -1
    col_amount = -1
    col_type = -1
    col_partner = -1
    col_category = -1
    
    for i, h in enumerate(headers):
        if "date" in h or "tØ§Ø±ÙŠØ®" in h: col_date = i
        elif "title" in h or "desc" in h or "detail" in h or "Ø§Ù„Ø¨ÙŠØ§Ù†" in h: col_title = i
        elif "amount" in h or "value" in h or "price" in h or "Ø§Ù„Ù…Ø¨Ù„Øº" in h: col_amount = i
        elif "type" in h or "Ù†ÙˆØ¹" in h: col_type = i
        elif "partner" in h or "vendor" in h or "client" in h or "Ø§Ù„Ø¬Ù‡Ø©" in h: col_partner = i
        elif "category" in h or "ØªØµÙ†ÙŠÙ" in h: col_category = i

    # Fallback to absolute index order if headers are missing
    if col_title == -1: col_title = 0
    if col_amount == -1: col_amount = 1
    if col_type == -1: col_type = 2

    import_count = 0
    errors = []

    for row_idx, row in enumerate(reader):
        if not row or len(row) < 2:
            continue
        try:
            # Extract basic data
            raw_title = row[col_title] if col_title < len(row) else "Imported Entry"
            raw_amount_str = row[col_amount].replace(",", "") if col_amount < len(row) else "0.0"
            raw_amount = abs(float(raw_amount_str))
            
            raw_type = "expense"
            if col_type != -1 and col_type < len(row):
                t_val = row[col_type].lower()
                if "inc" in t_val or "sales" in t_val or "Ø¯Ø®ÙˆÙ„" in t_val or "Ù…Ø¨ÙŠØ¹Ø§Øª" in t_val or "deposit" in t_val:
                    raw_type = "income"
            else:
                # Infer type from amount sign
                if float(raw_amount_str) > 0:
                    raw_type = "income"

            # Category
            raw_category = "COGS" if raw_type == "purchase" else "Rent & Utilities"
            if col_category != -1 and col_category < len(row) and row[col_category].strip():
                raw_category = row[col_category].strip()
            else:
                # Use NLP parser keyword mapping
                parsed = NlpService.parse_voice_text(raw_title, current_business.currency)
                raw_category = parsed["category"]
                if raw_type == "income":
                    raw_category = "Sales"

            # Partner
            raw_partner = "General"
            if col_partner != -1 and col_partner < len(row) and row[col_partner].strip():
                raw_partner = row[col_partner].strip()
            else:
                parsed = NlpService.parse_voice_text(raw_title, current_business.currency)
                raw_partner = parsed["partner_name"]

            # Date
            tx_date = datetime.utcnow()
            if col_date != -1 and col_date < len(row):
                try:
                    tx_date = datetime.strptime(row[col_date].strip(), "%Y-%m-%d")
                except ValueError:
                    try:
                        tx_date = datetime.strptime(row[col_date].strip(), "%d/%m/%Y")
                    except ValueError:
                        pass

            # Create transaction
            tx_data = TransactionCreate(
                title=raw_title,
                amount=raw_amount,
                transaction_type=raw_type,
                category=raw_category,
                partner_name=raw_partner,
                reference_number=f"IMP-{row_idx}",
                payment_method="Bank Transfer",
                status="Paid",
                description="CSV Import Statement Entry",
                invoice_attached=False,
                created_at=tx_date
            )

            # Insert via Service (it automatically audits them!)
            # Scopes directly to the active business
            db_tx = TransactionService.create_transaction(
                db, tx_data, current_user, business_id=current_business.id
            )
            
            import_count += 1
        except Exception as e:
            errors.append(f"Row {row_idx}: {str(e)}")

    return {"imported": import_count, "errors": errors}

@router.post("/chat")
def ai_conversational_chat(
    payload: dict,
    db: Session = Depends(get_db),
    current_business: Business = Depends(get_current_business)
):
    message = payload.get("message", "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message is empty.")
    
    from app.models.transaction import Transaction
    from app.ai.anomaly_service import AnomalyService
    anomalies = AnomalyService.detect_anomalies(db, current_business.id)
    transactions = db.query(Transaction).filter(Transaction.business_id == current_business.id).all()
    cur = current_business.currency
    country = current_business.country
    
    total_income = quantize_omr(sum(to_decimal(t.amount) for t in transactions if t.transaction_type == "income"))
    total_expense = quantize_omr(sum(to_decimal(t.amount) for t in transactions if t.transaction_type in ["expense", "purchase", "operational"]))
    current_cash = quantize_omr(to_decimal(current_business.starting_cash) + (total_income - total_expense))
    
    months_founded = current_business.months_founded or 1
    monthly_burn = total_expense / max(1, months_founded)
    runway = current_cash / monthly_burn if monthly_burn > 0 else 999.0
    
    profit = quantize_omr(total_income - total_expense)
    tax_payable = corporate_tax_payable(profit)
    profit_after_tax = quantize_omr(profit - tax_payable)
    
    msg_lower = message.lower()
    
    if any(k in msg_lower for k in ["runway", "burn", "cash", "survive", "Ø³ÙŠÙˆÙ„Ø©", "Ø±ØµÙŠØ¯", "Ù…ØªØ¨Ù‚ÙŠ"]):
        if monthly_burn == 0:
            reply = f"Your company currently has **{money_float(current_cash):,.3f} {cur}** in available cash. Since you have no recorded expenditures, your monthly burn rate is **0 {cur}/mo**, meaning your runway is indefinitely stable."
        else:
            reply = f"Your company has **{money_float(current_cash):,.3f} {cur}** in available cash. With a monthly burn rate of **{money_float(monthly_burn):,.3f} {cur}/mo**, your cash runway is approximately **{float(runway):.1f} months**."
            if runway < to_decimal("6.0"):
                reply += " âš ï¸ **Warning**: Your runway is under 6 months. Consider reducing expenses or increasing sales targets."
        return {"reply": reply}
        
    elif any(k in msg_lower for k in ["tax", "vat", "obligation", "authority", "Ø¶Ø±ÙŠØ¨Ø©", "Ø¶Ø±Ø§Ø¦Ø¨"]):
        reply = (
            f"Your active company uses profit-based corporate tax in **{country}** at **5%**. \n\n"
            f"- **Revenue**: {money_float(total_income):,.3f} {cur}\n"
            f"- **Expenses**: {money_float(total_expense):,.3f} {cur}\n"
            f"- **Profit before tax**: {money_float(profit):,.3f} {cur}\n"
            f"- **Tax payable**: **{money_float(tax_payable):,.3f} {cur}**\n"
            f"- **Profit after tax**: **{money_float(profit_after_tax):,.3f} {cur}**\n\n"
        )
        if current_business.tax_number:
            reply += f"Registered tax number: `{current_business.tax_number}`"
        else:
            reply += "*Tax number not registered. Complete registration details in your settings.*"
            if len(anomalies) > 5:
                reply += f"\n*...and {len(anomalies) - 5} more flags. Open the **Auditing** tab to view them all.*"
        return {"reply": reply}
        
    elif any(k in msg_lower for k in ["sales", "revenue", "income", "earn", "Ø¯Ø®Ù„", "Ù…Ø¨ÙŠØ¹Ø§Øª", "Ø¥ÙŠØ±Ø§Ø¯"]):
        reply = f"Your total recorded sales/revenue is **{money_float(total_income):,.3f} {cur}**. The primary source is logged from sales ledger invoicing."
        return {"reply": reply}
        
    elif any(k in msg_lower for k in ["expense", "cost", "spend", "purchase", "ØµØ±Ù", "Ù…ØµØ§Ø±ÙŠÙ", "Ù…Ø´ØªØ±ÙŠØ§Øª"]):
        reply = f"Total recorded expenditures stand at **{money_float(total_expense):,.3f} {cur}** (inclusive of VAT), which includes utilities, COGS inventory, and transport."
        return {"reply": reply}
        
    else:
        reply = (
            f"Hello! I am your **FinBee AI Financial Assistant** for **{current_business.name}**. \n\n"
            "Here are some specific queries I can help you with:\n"
            "- ðŸ“Š **Cash Runway**: Ask *'How is my runway?'* or *'What is my burn rate?'*\n"
            "- ðŸ’¸ **VAT Tax Liability**: Ask *'What is my VAT status?'* or *'How much tax is due?'*\n"
            "- ðŸ›¡ï¸ **Continuous Audit**: Ask *'Show audit issues'* or *'Check for duplicate invoices'*\n"
            "- ðŸ“ˆ **Totals**: Ask *'What are my total sales?'* or *'How much did I spend?'*"
        )
        return {"reply": reply}

@router.post("/public-chat")
def public_ai_chat(payload: dict):
    message = payload.get("message", "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message is empty.")
    
    msg_lower = message.lower()
    
    if any(k in msg_lower for k in ["vat", "tax", "Ø¶Ø±ÙŠØ¨Ø©", "Ø¶Ø±Ø§Ø¦Ø¨", "Ù†Ø³Ø¨Ø©"]):
        reply = (
            "Standard VAT rate in Oman is:\n"
            "- ðŸ‡´ðŸ‡² **Oman**: 5% (Mandatory registration threshold: 38,500 OMR)\n\n"
            "FinBee automatically tracks your turnover and flags if you need to register for VAT in Oman."
        )
    elif any(k in msg_lower for k in ["features", "what can you do", "help", "ÙˆØ¸Ø§Ø¦Ù", "Ù…ÙŠØ²Ø§Øª", "Ø®Ø¯Ù…Ø§Øª"]):
        reply = (
            "As the **FinBee AI Assistant**, I can help you with:\n"
            "1. ðŸ“ˆ **Financial Analytics**: Tracking sales, expenses, and margins.\n"
            "2. ðŸ›¡ï¸ **Automated Audit**: Scanning your records for missing receipts, anomalies, and duplications.\n"
            "3. ðŸ’¸ **VAT Compliance**: Automatically calculating input/output VAT and generating ready-to-file filing reports.\n"
            "4. ðŸ“Š **Scenario Projections**: Projecting burn rate, cash runway, and business solvency.\n\n"
            "Create a free account or sign in to get started!"
        )
    elif any(k in msg_lower for k in ["who are you", "what is finbee", "Ù…Ù† Ø£Ù†Øª", "Ù…Ø§ Ù‡Ùˆ"]):
        reply = (
            "I am the **FinBee AI Advisor**. FinBee is an intelligent financial operating system "
            "designed specifically for Omani SMEs. It handles automated bookkeeping, receipt OCR scan parsing, "
            "and Omani tax compliance."
        )
    else:
        reply = (
            "Hello! I am your **FinBee AI Advisor**. I am here to help you understand Omani financial compliance and how FinBee works.\n\n"
            "Feel free to ask me:\n"
            "- *'What is FinBee?'*\n"
            "- *'What is the Oman VAT rate?'*\n"
            "- *'What features do you offer?'*"
        )
    return {"reply": reply}

