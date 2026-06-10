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
    """
    if file.filename.split(".")[-1].lower() != "csv":
        raise HTTPException(status_code=400, detail="Only CSV statement uploads are supported.")

    content = await file.read()
    csv_text = content.decode("utf-8", errors="ignore")
    reader = csv.reader(io.StringIO(csv_text))
    
    headers = [h.strip().lower() for h in next(reader, [])]
    
    col_date = -1
    col_title = -1
    col_amount = -1
    col_type = -1
    col_partner = -1
    col_category = -1
    
    for i, h in enumerate(headers):
        if "date" in h or "tاريخ" in h: col_date = i
        elif "title" in h or "desc" in h or "detail" in h or "البيان" in h: col_title = i
        elif "amount" in h or "value" in h or "price" in h or "المبلغ" in h: col_amount = i
        elif "type" in h or "نوع" in h: col_type = i
        elif "partner" in h or "vendor" in h or "client" in h or "الجهة" in h: col_partner = i
        elif "category" in h or "تصنيف" in h: col_category = i

    if col_title == -1: col_title = 0
    if col_amount == -1: col_amount = 1
    if col_type == -1: col_type = 2

    import_count = 0
    errors = []

    for row_idx, row in enumerate(reader):
        if not row or len(row) < 2:
            continue
        try:
            raw_title = row[col_title] if col_title < len(row) else "Imported Entry"
            raw_amount_str = row[col_amount].replace(",", "") if col_amount < len(row) else "0.0"
            raw_amount = abs(float(raw_amount_str))
            
            raw_type = "expense"
            if col_type != -1 and col_type < len(row):
                t_val = row[col_type].lower()
                if "inc" in t_val or "sales" in t_val or "دخول" in t_val or "مبيعات" in t_val or "deposit" in t_val:
                    raw_type = "income"
            else:
                if float(raw_amount_str) > 0:
                    raw_type = "income"

            raw_category = "COGS" if raw_type == "purchase" else "Rent & Utilities"
            if col_category != -1 and col_category < len(row) and row[col_category].strip():
                raw_category = row[col_category].strip()
            else:
                parsed = NlpService.parse_voice_text(raw_title, current_business.currency)
                raw_category = parsed["category"]
                if raw_type == "income":
                    raw_category = "Sales"

            raw_partner = "General"
            if col_partner != -1 and col_partner < len(row) and row[col_partner].strip():
                raw_partner = row[col_partner].strip()
            else:
                parsed = NlpService.parse_voice_text(raw_title, current_business.currency)
                raw_partner = parsed["partner_name"]

            tx_date = datetime.utcnow()
            if col_date != -1 and col_date < len(row):
                try:
                    tx_date = datetime.strptime(row[col_date].strip(), "%Y-%m-%d")
                except ValueError:
                    try:
                        tx_date = datetime.strptime(row[col_date].strip(), "%d/%m/%Y")
                    except ValueError:
                        pass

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
                vat_applicable=True,
                invoice_attached=False,
                created_at=tx_date
            )

            db_tx = TransactionService.create_transaction(db, tx_data, current_user)
            db_tx.business_id = current_business.id
            db.commit()
            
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
    from app.constants.vat import GCC_TAX_PROFILES
    
    transactions = db.query(Transaction).filter(Transaction.business_id == current_business.id).all()
    cur = current_business.currency
    country = current_business.country
    
    total_income = sum(t.amount for t in transactions if t.transaction_type == "income")
    total_expense = sum(t.amount for t in transactions if t.transaction_type in ["expense", "purchase", "operational"])
    current_cash = current_business.starting_cash + (total_income - total_expense)
    
    months_founded = current_business.months_founded or 1
    monthly_burn = total_expense / max(1, months_founded)
    runway = current_cash / monthly_burn if monthly_burn > 0 else 999.0
    
    total_sales_vat = sum(t.vat_amount for t in transactions if t.transaction_type == "income")
    total_purchase_vat = sum(t.vat_amount for t in transactions if t.transaction_type in ["expense", "purchase", "operational"])
    net_vat = total_sales_vat - total_purchase_vat
    tax_profile = GCC_TAX_PROFILES.get(country, {"rate": 0.05})
    vat_pct = int(tax_profile["rate"] * 100)
    
    msg_lower = message.lower()
    
    if any(k in msg_lower for k in ["runway", "burn", "cash", "survive", "سيولة", "رصيد", "متبقي"]):
        if monthly_burn == 0:
            reply = f"Your company currently has **{current_cash:,.3f} {cur}** in available cash. Since you have no recorded expenditures, your monthly burn rate is **0 {cur}/mo**, meaning your runway is indefinitely stable."
        else:
            reply = f"Your company has **{current_cash:,.3f} {cur}** in available cash. With a monthly burn rate of **{monthly_burn:,.3f} {cur}/mo**, your cash runway is approximately **{runway:.1f} months**."
            if runway < 6.0:
                reply += " ⚠️ **Warning**: Your runway is under 6 months. Consider reducing expenses or increasing sales targets."
        return {"reply": reply}
        
    elif any(k in msg_lower for k in ["tax", "vat", "obligation", "authority", "ضريبة", "ضرائب"]):
        reply = (
            f"Your active company is registered for VAT in **{country}** (Standard Rate: **{vat_pct}%**). \n\n"
            f"- **Collected VAT (on Sales)**: {total_sales_vat:,.3f} {cur}\n"
            f"- **Deductible VAT (on Purchases)**: {total_purchase_vat:,.3f} {cur}\n"
            f"- **Net VAT Due**: **{net_vat:,.3f} {cur}** (positive means payable, negative means credit/refund).\n\n"
        )
        if current_business.vat_number:
            reply += f"Registered VAT TRN: `{current_business.vat_number}`"
        else:
            reply += "⚠️ *VAT number not registered. Complete registration details in your settings.*"
        return {"reply": reply}
        
    elif any(k in msg_lower for k in ["audit", "anomaly", "issue", "flag", "fraud", "تدقيق", "مخالفة"]):
        anomalies = AnomalyService.detect_anomalies(db, current_business.id)
        if not anomalies:
            reply = "🎉 **All books clean!** I scanned your financial records and found no duplicate invoices, rounded estimations, or suspicious price variances. Excellent compliance."
        else:
            reply = f"I detected **{len(anomalies)} compliance issues** in your records:\n\n"
            for idx, a in enumerate(anomalies[:5]):
                reply += f"{idx+1}. **{a['warning_type'].replace('_', ' ').title()}**: {a['message']}\n"
            if len(anomalies) > 5:
                reply += f"\n*...and {len(anomalies) - 5} more flags. Open the **Auditing** tab to view them all.*"
        return {"reply": reply}
        
    elif any(k in msg_lower for k in ["sales", "revenue", "income", "earn", "دخل", "مبيعات", "إيراد"]):
        reply = f"Your total recorded sales/revenue is **{total_income:,.3f} {cur}**. The primary source is logged from sales ledger invoicing."
        return {"reply": reply}
        
    elif any(k in msg_lower for k in ["expense", "cost", "spend", "purchase", "صرف", "مصاريف", "مشتريات"]):
        reply = f"Total recorded expenditures stand at **{total_expense:,.3f} {cur}** (inclusive of VAT), which includes utilities, COGS inventory, and transport."
        return {"reply": reply}
        
    else:
        reply = (
            f"Hello! I am your **FinSmart AI Financial Assistant** for **{current_business.name}**. \n\n"
            "Here are some specific queries I can help you with:\n"
            "- 📊 **Cash Runway**: Ask *'How is my runway?'* or *'What is my burn rate?'*\n"
            "- 💸 **VAT Tax Liability**: Ask *'What is my VAT status?'* or *'How much tax is due?'*\n"
            "- 🛡️ **Continuous Audit**: Ask *'Show audit issues'* or *'Check for duplicate invoices'*\n"
            "- 📈 **Totals**: Ask *'What are my total sales?'* or *'How much did I spend?'*"
        )
        return {"reply": reply}