from datetime import datetime, timedelta
from typing import Optional
import jwt
from fastapi import Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.user import User
from app.models.business import Business, BusinessUser

# Configuration
import os
SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    if os.getenv("ENVIRONMENT", "development").lower() in {"prod", "production"}:
        raise RuntimeError("SECRET_KEY environment variable is required in production.")
    SECRET_KEY = "DEV_ONLY_CHANGE_ME_FINBEE_SECRET"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60

# Short-lived token issued after password check but before the emailed code is
# verified. It cannot be used to call any protected route — only /auth/2fa/verify accepts it.
MFA_PENDING_EXPIRE_MINUTES = 5

from pwdlib import PasswordHash
from pwdlib.hashers.bcrypt import BcryptHasher

password_hash = PasswordHash(hashers=[BcryptHasher()])

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return password_hash.verify(plain_password, hashed_password)
    except Exception:
        return False

def get_password_hash(password: str) -> str:
    return password_hash.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire, "iat": datetime.utcnow(), "type": "access"})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


# --- Email-based 2FA / login verification helpers ---

OTP_EXPIRE_MINUTES = 10

def generate_otp_code() -> str:
    """Generate a random 6-digit numeric code for email-based login verification."""
    import secrets
    return f"{secrets.randbelow(1000000):06d}"


def otp_expiry_time() -> datetime:
    return datetime.utcnow() + timedelta(minutes=OTP_EXPIRE_MINUTES)


def verify_otp_code(stored_code: Optional[str], stored_expiry: Optional[datetime], submitted_code: str) -> bool:
    """Check a submitted 6-digit code against the stored code and its expiry.
    Fails closed: any missing piece (no code set, no expiry, expired) returns False."""
    if not stored_code or not stored_expiry or not submitted_code:
        return False
    if datetime.utcnow() > stored_expiry:
        return False
    return stored_code == submitted_code.strip()


def create_mfa_pending_token(username: str) -> str:
    """Issued right after a correct password check, before the emailed code is verified.
    Carries a distinct 'scope' claim so it can never be accepted as a full access token."""
    to_encode = {
        "sub": username,
        "scope": "mfa_pending",
        "exp": datetime.utcnow() + timedelta(minutes=MFA_PENDING_EXPIRE_MINUTES),
    }
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def decode_mfa_pending_token(token: str) -> str:
    """Validate an MFA-pending token and return the username. Raises 401 on any failure."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired verification session. Please log in again.",
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        if payload.get("scope") != "mfa_pending":
            raise credentials_exception
        username = payload.get("sub")
        if not username:
            raise credentials_exception
        return username
    except jwt.PyJWTError:
        raise credentials_exception


def get_current_user(request: Request, token: Optional[str] = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    # Query tokens are only kept for report downloads/print previews. All other
    # API routes must use the Authorization header to avoid leaking tokens in URLs.
    if not token:
        path = request.url.path
        if path.startswith("/api/reports/"):
            token = request.query_params.get("token")

    if not token:
        raise credentials_exception
        
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("sub")
        # A pending-verification token must never grant access to protected routes.
        if payload.get("scope") == "mfa_pending":
            raise credentials_exception
        if user_id is None or payload.get("type") != "access":
            raise credentials_exception
        user_id = int(user_id)
    except jwt.PyJWTError:
        raise credentials_exception
    except (TypeError, ValueError):
        raise credentials_exception
        
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise credentials_exception
    return user

def get_current_business(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Business:
    # Check Header X-Business-ID or query params
    biz_id_str = request.headers.get("X-Business-ID") or request.query_params.get("business_id")
    
    if biz_id_str:
        try:
            biz_id = int(biz_id_str)
            member = db.query(BusinessUser).filter(
                BusinessUser.business_id == biz_id,
                BusinessUser.user_id == current_user.id
            ).first()
            if not member:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access denied to this business."
                )
            biz = db.query(Business).filter(Business.id == biz_id).first()
            if not biz:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Business not found."
                )
            # Inject active role on business model dynamically
            biz.active_role = member.role
            return biz
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid business_id."
            )
            
    # Default to user's first business membership
    member = db.query(BusinessUser).filter(BusinessUser.user_id == current_user.id).first()
    if not member:
        # Create a default business if somehow missing
        biz_name = f"{current_user.username}'s Business"
        first_biz = Business(
            name=biz_name,
            owner_id=current_user.id,
            industry=current_user.industry or "General",
            country=current_user.country or "Oman",
            currency=current_user.currency or "OMR",
            tax_registered=current_user.tax_registered or False,
            tax_number=current_user.tax_number,
            starting_cash=current_user.starting_cash or 10000.0,
            monthly_budget=current_user.monthly_budget or 0.0,
            months_founded=1
        )
        db.add(first_biz)
        db.commit()
        db.refresh(first_biz)
        
        member = BusinessUser(
            business_id=first_biz.id,
            user_id=current_user.id,
            role="Owner"
        )
        db.add(member)
        db.commit()
        
    biz = db.query(Business).filter(Business.id == member.business_id).first()
    if biz:
        biz.active_role = member.role
        return biz
        
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="No active business found for this user."
    )

