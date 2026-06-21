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
    feed = RecommendationsService.generate_recommendations(db, current_business)
    return feed

@router.post("/import", status_code=status.HTTP_201_CREATED)
async def import_historical_data_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    current_business: Business = Depends(get_current_business)
):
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
        if "date" in h: col_date = i
        elif "title" in h or "desc" in h: col_title = i
        elif "amount" in h or "value" in h: col_amount = i
        elif "type" in h: col_type = i
        elif "partner" in h or "vendor" in h: col_partner = i
        elif "category" in h: col_category = i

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
                if "inc" in t_val or "sales" in t_val or "deposit" in t_val:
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
                description="CSV Import Entry",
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
    
    if any(k in msg_lower for k in ["runway", "burn", "cash", "survive"]):
        if monthly_burn == 0:
            reply = f"Your company has **{current_cash:,.3f} {cur}** in cash. Burn rate is **0 {cur}/mo**, runway is stable."
        else:
            reply = f"Your company has **{current_cash:,.3f} {cur}** in cash. With a burn rate of **{monthly_burn:,.3f} {cur}/mo**, runway is **{runway:.1f} months**."
            if runway < 6.0:
                reply += " ⚠️ **Warning**: Runway is under 6 months."
        return {"reply": reply}
        
    elif any(k in msg_lower for k in ["tax", "vat", "obligation"]):
        reply = (
            f"Registered for VAT in **{country}** (Rate: **{vat_pct}%**). \n\n"
            f"- **Collected VAT**: {total_sales_vat:,.3f} {cur}\n"
            f"- **Deductible VAT**: {total_purchase_vat:,.3f} {cur}\n"
            f"- **Net VAT Due**: **{net_vat:,.3f} {cur}**.\n\n"
        )
        if current_business.vat_number:
            reply += f"TRN: `{current_business.vat_number}`"
        return {"reply": reply}
        
    elif any(k in msg_lower for k in ["audit", "anomaly", "issue", "flag"]):
        anomalies = AnomalyService.detect_anomalies(db, current_business.id)
        if not anomalies:
            reply = "🎉 **All books clean!** I found no compliance anomalies."
        else:
            reply = f"I detected **{len(anomalies)} compliance flags**:\n\n"
            for idx, a in enumerate(anomalies[:5]):
                reply += f"{idx+1}. **{a['warning_type'].replace('_', ' ').title()}**: {a['message']}\n"
        return {"reply": reply}
        
    elif any(k in msg_lower for k in ["sales", "revenue", "income"]):
        reply = f"Your total sales stand at **{total_income:,.3f} {cur}**."
        return {"reply": reply}
        
    elif any(k in msg_lower for k in ["expense", "cost", "spend"]):
        reply = f"Total expenditures stand at **{total_expense:,.3f} {cur}**."
        return {"reply": reply}
        
    else:
        reply = (
            f"Hello! I am your **FinSmart AI Advisor** for **{current_business.name}**. \n\n"
            "Try asking me:\n"
            "- *'How is my runway?'*\n"
            "- *'What is my VAT status?'*\n"
            "- *'Do I have any audit issues?'*"
        )
        return {"reply": reply}

@router.post("/public-chat")
def public_ai_chat(payload: dict):
    message = payload.get("message", "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message is empty.")
    
    msg_lower = message.lower()
    if any(k in msg_lower for k in ["vat", "tax"]):
        reply = (
            "GCC VAT rates:\n"
            "- 🇴🇲 **Oman**: 5% | 🇦🇪 **UAE**: 5% | 🇸🇦 **KSA**: 15% | 🇧🇭 **Bahrain**: 10%"
        )
    elif any(k in msg_lower for k in ["features", "what can you do"]):
        reply = "I handle bookkeeping, audit checks, VAT calculations, and runway forecasting."
    else:
        reply = "Welcome to FinSmart! Ask me about GCC VAT rates or platform features."
    return {"reply": reply}