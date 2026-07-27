from dotenv import load_dotenv
load_dotenv()  # must run before anything below reads SMTP_* / SECRET_KEY env vars
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
import os

from app.database.connection import engine, Base
from app.models.business import Business, BusinessUser, BusinessTaxProfile
from app.models.transaction_audit_log import TransactionAuditLog
from app.routes import transactions, summary, tax, audit, dashboard, reports, auth, businesses, ai

# Initialize Database Tables
Base.metadata.create_all(bind=engine)

def migrate_existing_data():
    from app.database.connection import SessionLocal, engine
    from sqlalchemy import inspect, text
    
    # 1. Run dynamic ALTER TABLE if column is missing
    try:
        inspector = inspect(engine)
        if "transactions" in inspector.get_table_names():
            columns = [c["name"] for c in inspector.get_columns("transactions")]
            db = SessionLocal()
            modified = False
            if "user_id" not in columns:
                db.execute(text("ALTER TABLE transactions ADD COLUMN user_id INTEGER DEFAULT 1"))
                modified = True
            if "business_id" not in columns:
                db.execute(text("ALTER TABLE transactions ADD COLUMN business_id INTEGER"))
                modified = True
            if "partner_name" not in columns:
                db.execute(text("ALTER TABLE transactions ADD COLUMN partner_name VARCHAR DEFAULT 'General'"))
                modified = True
            if "reference_number" not in columns:
                db.execute(text("ALTER TABLE transactions ADD COLUMN reference_number VARCHAR"))
                modified = True
            if "payment_method" not in columns:
                db.execute(text("ALTER TABLE transactions ADD COLUMN payment_method VARCHAR DEFAULT 'Bank Transfer'"))
                modified = True
            if "status" not in columns:
                db.execute(text("ALTER TABLE transactions ADD COLUMN status VARCHAR DEFAULT 'Paid'"))
                modified = True
            if "description" not in columns:
                db.execute(text("ALTER TABLE transactions ADD COLUMN description VARCHAR"))
                modified = True
            if "net_amount" not in columns:
                db.execute(text("ALTER TABLE transactions ADD COLUMN net_amount NUMERIC(12, 3) DEFAULT 0.000 NOT NULL"))
                modified = True
            if modified:
                db.commit()
            db.close()

        # Email-verification columns on the existing users table — must run before any
        # ORM query against User below, since the model already declares these fields.
        if "users" in inspector.get_table_names():
            columns = [c["name"] for c in inspector.get_columns("users")]
            db = SessionLocal()
            modified = False
            if "otp_code" not in columns:
                db.execute(text("ALTER TABLE users ADD COLUMN otp_code VARCHAR"))
                modified = True
            if "otp_expires_at" not in columns:
                db.execute(text("ALTER TABLE users ADD COLUMN otp_expires_at DATETIME"))
                modified = True
            if "tax_registered" not in columns:
                db.execute(text("ALTER TABLE users ADD COLUMN tax_registered BOOLEAN DEFAULT 0"))
                if "vat_registered" in columns:
                    db.execute(text("UPDATE users SET tax_registered = vat_registered WHERE tax_registered IS NULL OR tax_registered = 0"))
                modified = True
            if "tax_number" not in columns:
                db.execute(text("ALTER TABLE users ADD COLUMN tax_number VARCHAR"))
                if "vat_number" in columns:
                    db.execute(text("UPDATE users SET tax_number = vat_number WHERE tax_number IS NULL"))
                modified = True
            if modified:
                db.commit()
            db.close()

        if "businesses" in inspector.get_table_names():
            columns = [c["name"] for c in inspector.get_columns("businesses")]
            db = SessionLocal()
            modified = False
            if "tax_registered" not in columns:
                db.execute(text("ALTER TABLE businesses ADD COLUMN tax_registered BOOLEAN DEFAULT 0"))
                if "vat_registered" in columns:
                    db.execute(text("UPDATE businesses SET tax_registered = vat_registered WHERE tax_registered IS NULL OR tax_registered = 0"))
                modified = True
            if "tax_number" not in columns:
                db.execute(text("ALTER TABLE businesses ADD COLUMN tax_number VARCHAR"))
                if "vat_number" in columns:
                    db.execute(text("UPDATE businesses SET tax_number = vat_number WHERE tax_number IS NULL"))
                modified = True
            if modified:
                db.commit()
            db.close()

        if "business_tax_profiles" in inspector.get_table_names():
            columns = [c["name"] for c in inspector.get_columns("business_tax_profiles")]
            db = SessionLocal()
            modified = False
            if "riyada_registered" not in columns:
                db.execute(text("ALTER TABLE business_tax_profiles ADD COLUMN riyada_registered BOOLEAN DEFAULT 0"))
                modified = True
            if "tax_deductions" not in columns:
                db.execute(text("ALTER TABLE business_tax_profiles ADD COLUMN tax_deductions FLOAT DEFAULT 0.0"))
                modified = True
            if "depreciation_amortization" not in columns:
                db.execute(text("ALTER TABLE business_tax_profiles ADD COLUMN depreciation_amortization FLOAT DEFAULT 0.0"))
                modified = True
            if "current_assets" not in columns:
                db.execute(text("ALTER TABLE business_tax_profiles ADD COLUMN current_assets FLOAT DEFAULT 0.0"))
                modified = True
            if "current_liabilities" not in columns:
                db.execute(text("ALTER TABLE business_tax_profiles ADD COLUMN current_liabilities FLOAT DEFAULT 0.0"))
                modified = True
            if "inventory" not in columns:
                db.execute(text("ALTER TABLE business_tax_profiles ADD COLUMN inventory FLOAT DEFAULT 0.0"))
                modified = True
            if "operating_cash_flow" not in columns:
                db.execute(text("ALTER TABLE business_tax_profiles ADD COLUMN operating_cash_flow FLOAT DEFAULT 0.0"))
                modified = True
            if modified:
                db.commit()
            db.close()
    except Exception as e:
        print(f"Migration column check error: {e}")

    from app.models.user import User
    from app.models.business import Business, BusinessUser, BusinessTaxProfile
    from app.models.transaction import Transaction
    db = SessionLocal()
    try:
        # Check if users table exists first
        inspector = inspect(engine)
        if "users" not in inspector.get_table_names():
            return
            
        users = db.query(User).all()
        for user in users:
            first_biz = db.query(Business).filter(Business.owner_id == user.id).first()
            if not first_biz:
                first_biz = Business(
                    name=f"{user.username}'s Business",
                    owner_id=user.id,
                    industry=user.industry or "General",
                    country=user.country or "Oman",
                    currency=user.currency or "OMR",
                    tax_registered=user.tax_registered or False,
                    tax_number=user.tax_number,
                    starting_cash=user.starting_cash or 10000.0,
                    monthly_budget=user.monthly_budget or 0.0,
                    months_founded=1
                )
                db.add(first_biz)
                db.commit()
                db.refresh(first_biz)

                biz_user = BusinessUser(
                    business_id=first_biz.id,
                    user_id=user.id,
                    role="Owner"
                )
                db.add(biz_user)
                db.commit()

            db.query(Transaction).filter(
                Transaction.user_id == user.id,
                Transaction.business_id == None
            ).update({Transaction.business_id: first_biz.id})
            db.commit()

        # Seed default BusinessTaxProfile for all businesses if missing
        all_businesses = db.query(Business).all()
        for biz in all_businesses:
            profile = db.query(BusinessTaxProfile).filter(BusinessTaxProfile.business_id == biz.id).first()
            if not profile:
                profile = BusinessTaxProfile(
                    business_id=biz.id,
                    share_capital=biz.starting_cash or 10000.0,
                    employee_headcount=5,
                    is_restricted_category=False,
                    is_free_zone=False,
                    has_economic_substance=False,
                    only_qualifying_activities=False,
                    passes_de_minimis=False,
                    elects_sbr=False,
                    saudi_gcc_ownership_pct=100.0,
                    is_rhq=False,
                    provisions=0.0,
                    is_multinational_pillar2=False,
                    foreign_ownership_pct=0.0
                )
                db.add(profile)
        db.commit()
    except Exception as e:
        print(f"Migration error: {e}")
        db.rollback()
    finally:
        db.close()

migrate_existing_data()

app = FastAPI(
    title="FinBee API",
    description="AI-powered financial operating system for Omani SMEs",
    version="2.0.0"
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Auth (no prefix on auth itself — it sets its own)
app.include_router(auth.router, prefix="/api")

# Protected API Routers
app.include_router(transactions.router, prefix="/api")
app.include_router(summary.router, prefix="/api")
app.include_router(tax.router, prefix="/api")
app.include_router(audit.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")
app.include_router(reports.router, prefix="/api")
app.include_router(businesses.router, prefix="/api")
app.include_router(ai.router, prefix="/api")

# Serve Frontend static assets
static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

@app.get("/", response_class=HTMLResponse)
def read_root():
    index_path = os.path.join(os.path.dirname(__file__), "static", "index.html")
    if os.path.exists(index_path):
        with open(index_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read(), status_code=200)
    return HTMLResponse(content="<h1>FinBee API v2.0</h1>", status_code=200)
