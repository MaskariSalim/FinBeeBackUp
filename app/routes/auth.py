from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.database.connection import get_db
from app.models.user import User
from app.models.business import Business, BusinessUser
from app.schemas.transaction_schema import UserRegister, UserLogin, TokenResponse, UserProfileResponse, UserOnboard, UserUpdate, PasswordChange
from app.utils.security import get_password_hash, verify_password, create_access_token, get_current_user
from app.constants.vat import GCC_TAX_PROFILES

router = APIRouter(prefix="/auth", tags=["Authentication"])

@router.post("/register", response_model=UserProfileResponse, status_code=status.HTTP_201_CREATED)
def register(user_data: UserRegister, db: Session = Depends(get_db)):
    # Check if username or email already exists
    existing_user = db.query(User).filter(
        (User.username == user_data.username) | (User.email == user_data.email)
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
    password_hash = get_password_hash(user_data.password)

    db_user = User(
        username=user_data.username,
        email=user_data.email,
        password_hash=password_hash,
        country=country,
        currency=profile["currency"],
        starting_cash=10000.0,
        onboarding_complete=False
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)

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
    db.commit()
    db.refresh(first_biz)

    # Assign Creator as Owner role
    membership = BusinessUser(
        business_id=first_biz.id,
        user_id=db_user.id,
        role="Owner"
    )
    db.add(membership)
    db.commit()

    return db_user

@router.post("/login", response_model=TokenResponse)
def login(login_data: UserLogin, db: Session = Depends(get_db)):
    user = db.query(User).filter(
        (User.username == login_data.username) | (User.email == login_data.username)
    ).first()
    
    if not user or not verify_password(login_data.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password."
        )

    token = create_access_token(data={"sub": user.username})
    return {"access_token": token, "token_type": "bearer"}

@router.get("/me", response_model=UserProfileResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return current_user

@router.post("/onboard", response_model=UserProfileResponse)
def onboard(onboard_data: UserOnboard, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    current_user.starting_cash = onboard_data.starting_cash
    current_user.industry = onboard_data.industry
    current_user.vat_registered = onboard_data.vat_registered
    current_user.vat_number = onboard_data.vat_number
    current_user.income_sources = onboard_data.income_sources
    current_user.major_expenses = onboard_data.major_expenses
    current_user.monthly_budget = onboard_data.monthly_budget
    current_user.onboarding_complete = True

    first_biz = db.query(Business).filter(Business.owner_id == current_user.id).first()
    if first_biz:
        first_biz.starting_cash = onboard_data.starting_cash
        first_biz.industry = onboard_data.industry
        first_biz.vat_registered = onboard_data.vat_registered
        first_biz.vat_number = onboard_data.vat_number
        first_biz.monthly_budget = onboard_data.monthly_budget
        first_biz.months_founded = getattr(onboard_data, "months_founded", 1)

    db.commit()
    db.refresh(current_user)
    return current_user

@router.put("/update", response_model=UserProfileResponse)
def update_profile(update_data: UserUpdate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    new_token = None
    if update_data.username:
        existing = db.query(User).filter(User.username == update_data.username, User.id != current_user.id).first()
        if existing:
            raise HTTPException(status_code=400, detail="Username already taken.")
        current_user.username = update_data.username
        new_token = create_access_token(data={"sub": current_user.username})
    if update_data.email:
        existing = db.query(User).filter(User.email == update_data.email, User.id != current_user.id).first()
        if existing:
            raise HTTPException(status_code=400, detail="Email already registered.")
        current_user.email = update_data.email
    db.commit()
    db.refresh(current_user)
    
    current_user.access_token = new_token
    return current_user

@router.post("/change-password")
def change_password(data: PasswordChange, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(data.old_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Incorrect old password.")
    current_user.password_hash = get_password_hash(data.new_password)
    db.commit()
    return {"detail": "Password updated successfully."}