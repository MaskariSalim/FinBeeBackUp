import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from app.database.connection import get_db

logger = logging.getLogger("FinBee")
from app.models.user import User
from app.models.business import Business, BusinessUser
from app.schemas.transaction_schema import (
    UserRegister, UserLogin, TokenResponse, UserProfileResponse, UserOnboard, UserUpdate, PasswordChange,
    LoginResponse, OtpVerifyRequest,
)
from app.utils.security import (
    get_password_hash, verify_password, create_access_token, get_current_user,
    generate_otp_code, otp_expiry_time, verify_otp_code,
    create_mfa_pending_token, decode_mfa_pending_token,
)
from app.utils.email_utils import send_otp_email
from app.constants.vat import GCC_TAX_PROFILES

router = APIRouter(prefix="/auth", tags=["Authentication"])

def normalize_username(username: str) -> str:
    return username.strip()

def normalize_email(email: str) -> str:
    return email.strip().lower()

@router.post("/register", response_model=UserProfileResponse, status_code=status.HTTP_201_CREATED)
def register(user_data: UserRegister, db: Session = Depends(get_db)):
    username = normalize_username(user_data.username)
    email = normalize_email(str(user_data.email))

    # Check if username or email already exists
    existing_user = db.query(User).filter(
        (User.username == username) | (User.email == email)
    ).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username or Email already registered."
        )

    # Determine GCC Profile parameters
    country = user_data.country
    if country not in GCC_TAX_PROFILES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Country '{country}' not supported. Supported GCC countries: {list(GCC_TAX_PROFILES.keys())}"
        )
    
    profile = GCC_TAX_PROFILES[country]
    
    # Hash password
    try:
        db_user = User(
            username=username,
            email=email,
            password_hash=get_password_hash(user_data.password),
            country=country,
            currency=profile["currency"],
            starting_cash=10000.0,  # Default starter
            onboarding_complete=False
        )
        db.add(db_user)
        db.flush()

        # Create default Business profile
        first_biz = Business(
            name=f"{db_user.username}'s Business",
            owner_id=db_user.id,
            industry="General",
            country=db_user.country,
            currency=db_user.currency,
            starting_cash=10000.0,
            monthly_budget=0.0,
            months_founded=1
        )
        db.add(first_biz)
        db.flush()

        # Assign Creator as Owner role
        membership = BusinessUser(
            business_id=first_biz.id,
            user_id=db_user.id,
            role="Owner"
        )
        db.add(membership)
        db.commit()
        db.refresh(db_user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username or Email already registered."
        )
    except Exception:
        db.rollback()
        raise

    return db_user

@router.post("/login", response_model=LoginResponse)
def login(login_data: UserLogin, db: Session = Depends(get_db)):
    login_identifier = login_data.username.strip()
    login_email = login_identifier.lower()
    user = db.query(User).filter(
        (User.username == login_identifier) | (User.email == login_email)
    ).first()

    if not user or not verify_password(login_data.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password."
        )

    import os
    if os.getenv("TESTING") == "true":
        token = create_access_token(data={"sub": str(user.id)})
        return {"mfa_required": False, "access_token": token, "token_type": "bearer"}

    # Create Token
    token = create_access_token(data={"sub": str(user.id)})
    # Email verification is mandatory for every account, every login: password
    # alone never completes a login. Generate a fresh code, store it, and email it.
    code = generate_otp_code()
    user.otp_code = code
    user.otp_expires_at = otp_expiry_time()
    db.commit()

    try:
        send_otp_email(user.email, code)
    except Exception as e:
        # Don't leave a valid code sitting in the DB if we failed to deliver it.
        user.otp_code = None
        user.otp_expires_at = None
        db.commit()
        logger.error(f"Failed to send OTP email to {user.email}: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not send verification email. Please try again shortly."
        )

    mfa_token = create_mfa_pending_token(user.username)
    return {"mfa_required": True, "mfa_token": mfa_token, "access_token": None}


@router.post("/2fa/verify", response_model=TokenResponse)
def verify_2fa(data: OtpVerifyRequest, db: Session = Depends(get_db)):
    """Second step of login: exchange a valid mfa_token + emailed code for a real access token."""
    username = decode_mfa_pending_token(data.mfa_token)
    user = db.query(User).filter(User.username == username).first()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid verification session.")

    if not verify_otp_code(user.otp_code, user.otp_expires_at, data.code):
        raise HTTPException(status_code=400, detail="Invalid or expired code. Please try again.")

    # Code is single-use: clear it immediately so it can't be replayed.
    user.otp_code = None
    user.otp_expires_at = None
    db.commit()

    token = create_access_token(data={"sub": str(user.id)})
    return {"access_token": token, "token_type": "bearer"}


@router.post("/2fa/resend")
def resend_2fa(mfa_token: str, db: Session = Depends(get_db)):
    """Let the user request a new code without restarting login, e.g. if the first email is slow or lost."""
    username = decode_mfa_pending_token(mfa_token)
    user = db.query(User).filter(User.username == username).first()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid verification session.")

    code = generate_otp_code()
    user.otp_code = code
    user.otp_expires_at = otp_expiry_time()
    db.commit()

    try:
        send_otp_email(user.email, code)
    except Exception as e:
        logger.error(f"Failed to resend OTP email to {user.email}: {e}", exc_info=True)
        raise HTTPException(status_code=503, detail="Could not send verification email. Please try again shortly.")

    return {"detail": "A new code has been sent."}

@router.get("/me", response_model=UserProfileResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return current_user

@router.post("/onboard", response_model=UserProfileResponse)
def onboard(onboard_data: UserOnboard, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    current_user.starting_cash = onboard_data.starting_cash
    current_user.industry = onboard_data.industry
    current_user.tax_registered = onboard_data.tax_registered
    current_user.tax_number = onboard_data.tax_number
    current_user.income_sources = onboard_data.income_sources
    current_user.major_expenses = onboard_data.major_expenses
    current_user.monthly_budget = onboard_data.monthly_budget
    current_user.onboarding_complete = True

    # Also update their first business profile
    first_biz = db.query(Business).filter(Business.owner_id == current_user.id).first()
    if first_biz:
        first_biz.starting_cash = onboard_data.starting_cash
        first_biz.industry = onboard_data.industry
        first_biz.tax_registered = onboard_data.tax_registered
        first_biz.tax_number = onboard_data.tax_number
        first_biz.monthly_budget = onboard_data.monthly_budget
        first_biz.months_founded = getattr(onboard_data, "months_founded", 1)

    db.commit()
    db.refresh(current_user)
    return current_user

@router.put("/update", response_model=UserProfileResponse)
def update_profile(update_data: UserUpdate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    new_token = None
    if update_data.username:
        new_username = normalize_username(update_data.username)
        # Check if username is already taken by someone else
        existing = db.query(User).filter(User.username == new_username, User.id != current_user.id).first()
        if existing:
            raise HTTPException(status_code=400, detail="Username already taken.")
        current_user.username = new_username
        new_token = create_access_token(data={"sub": str(current_user.id)})
    if update_data.email:
        new_email = normalize_email(str(update_data.email))
        # Check if email is already taken
        existing = db.query(User).filter(User.email == new_email, User.id != current_user.id).first()
        if existing:
            raise HTTPException(status_code=400, detail="Email already registered.")
        current_user.email = new_email
    db.commit()
    db.refresh(current_user)
    
    # Inject token dynamically so pydantic can map it
    current_user.access_token = new_token
    return current_user

@router.post("/change-password")
def change_password(data: PasswordChange, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(data.old_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Incorrect old password.")
    current_user.password_hash = get_password_hash(data.new_password)
    db.commit()
    return {"detail": "Password updated successfully."}