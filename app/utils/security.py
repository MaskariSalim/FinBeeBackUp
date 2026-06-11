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
SECRET_KEY = "SUPER_SECRET_FINSMART_KEY_GCC_2026"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60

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
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def get_current_user(request: Request, token: Optional[str] = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    # Check if token is passed in query params (useful for window.open print page)
    if not token:
        token = request.query_params.get("token")

    if not token:
        raise credentials_exception
        
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except jwt.PyJWTError:
        raise credentials_exception
        
    user = db.query(User).filter(User.username == username).first()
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
            # Verify user belongs to this business
            member = db.query(BusinessUser).filter(
                BusinessUser.business_id == biz_id,
                BusinessUser.user_id == current_user.id
            ).first()
            if member:
                biz = db.query(Business).filter(Business.id == biz_id).first()
                if biz:
                    # Inject active role on business model dynamically
                    biz.active_role = member.role
                    return biz
        except ValueError:
            pass
            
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
            vat_registered=current_user.vat_registered or False,
            vat_number=current_user.vat_number,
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