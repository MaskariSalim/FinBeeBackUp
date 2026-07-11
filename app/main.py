from dotenv import load_dotenv
load_dotenv()  # must run before anything below imports app.utils.security

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError, HTTPException
import os
import logging

# Server-side error logging. Writes to a file so ops can inspect failures
# without any stack trace ever reaching the frontend.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler("finbee_server.log"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger("Finbee")  # matches the logger name already used in app/routes/auth.py

from app.database.connection import engine, Base
from app.models.business import Business, BusinessUser, BusinessTaxProfile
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
            if modified:
                db.commit()
            db.close()

        # 2FA columns on the existing users table — must run before any ORM query
        # against User below, since the model already declares these fields.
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
                    vat_registered=user.vat_registered or False,
                    vat_number=user.vat_number,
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
    title="Finbee API",
    description="AI-powered financial platform for GCC SMEs — Oman, KSA, UAE, Bahrain, Qatar, Kuwait",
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

# --- Error handling: log full detail server-side, return only a generic message to the client ---

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    logger.warning(f"Validation error on {request.method} {request.url.path}: {exc.errors()}")
    return JSONResponse(status_code=422, content={"detail": "Invalid request data."})

@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    logger.info(f"HTTP {exc.status_code} on {request.method} {request.url.path}: {exc.detail}")
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)

@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    # Anything unexpected: full traceback goes to the server log only.
    # The client gets a flat, generic message — no stack trace, no exception type, no file paths.
    logger.error(f"Unhandled error on {request.method} {request.url.path}", exc_info=True)
    return JSONResponse(status_code=500, content={"detail": "An internal error occurred. Please try again later."})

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
    return HTMLResponse(content="<h1>Finbee API v2.0</h1>", status_code=200)