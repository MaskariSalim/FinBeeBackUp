from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from typing import List

from app.database.connection import get_db
from app.models.user import User
from app.models.business import Business, BusinessUser
from app.schemas.business_schema import BusinessCreate, BusinessResponse, TeammateInvite, TeammateResponse
from app.utils.security import get_current_user, get_current_business

router = APIRouter(prefix="/businesses", tags=["Businesses"])

@router.get("", response_model=List[BusinessResponse])
def get_businesses(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """
    Returns all businesses that the current user belongs to.
    """
    memberships = db.query(BusinessUser).filter(BusinessUser.user_id == current_user.id).all()
    if not memberships:
        # Auto-provision a default business for the user (handles legacy seeds or unit tests setup)
        first_biz = Business(
            name=f"{current_user.username}'s Business",
            owner_id=current_user.id,
            industry=current_user.industry or "General",
            country=current_user.country or "Oman",
            currency=current_user.currency or "OMR",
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
        memberships = [member]

    results = []
    for m in memberships:
        biz = db.query(Business).filter(Business.id == m.business_id).first()
        if biz:
            # Set dynamic active role
            biz.active_role = m.role
            results.append(biz)
    return results

@router.post("", response_model=BusinessResponse, status_code=status.HTTP_201_CREATED)
def create_business(
    biz_data: BusinessCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Creates a new business profile and assigns the creator as the Owner.
    """
    if biz_data.country != "Oman" or biz_data.currency != "OMR":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only Omani business profiles (OMR currency) are supported under the Oman-strict configuration."
        )

    db_biz = Business(
        name=biz_data.name,
        owner_id=current_user.id,
        industry=biz_data.industry,
        country=biz_data.country,
        currency=biz_data.currency,
        starting_cash=biz_data.starting_cash,
        monthly_budget=biz_data.monthly_budget,
        tax_registered=biz_data.tax_registered,
        tax_number=biz_data.tax_number,
        months_founded=biz_data.months_founded
    )
    db.add(db_biz)
    db.commit()
    db.refresh(db_biz)

    # Assign Creator as Owner role
    membership = BusinessUser(
        business_id=db_biz.id,
        user_id=current_user.id,
        role="Owner"
    )
    db.add(membership)
    db.commit()

    db_biz.active_role = "Owner"
    return db_biz

@router.get("/{business_id}/teammates", response_model=List[TeammateResponse])
def get_teammates(
    business_id: int,
    db: Session = Depends(get_db),
    current_business: Business = Depends(get_current_business)
):
    """
    Returns list of members in the active business.
    """
    if current_business.id != business_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this business.")

    members = db.query(BusinessUser).filter(BusinessUser.business_id == business_id).all()
    results = []
    for m in members:
        user = db.query(User).filter(User.id == m.user_id).first()
        if user:
            results.append(TeammateResponse(
                user_id=user.id,
                username=user.username,
                email=user.email,
                role=m.role
            ))
    return results

@router.post("/{business_id}/teammates", response_model=TeammateResponse)
def add_teammate(
    business_id: int,
    invite: TeammateInvite,
    db: Session = Depends(get_db),
    current_business: Business = Depends(get_current_business)
):
    """
    Adds a new user to the business. Only Owner role allowed.
    """
    if current_business.id != business_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    
    if current_business.active_role != "Owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the Business Owner can invite teammates."
        )

    username_or_email = invite.username_or_email.strip()
    email_candidate = username_or_email.lower()

    # Find the user by username or email
    user = db.query(User).filter(
        (User.username == username_or_email) | (User.email == email_candidate)
    ).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User '{invite.username_or_email}' not found on FinBee. Invite them to register first."
        )

    # Check if already a member
    existing = db.query(BusinessUser).filter(
        BusinessUser.business_id == business_id,
        BusinessUser.user_id == user.id
    ).first()

    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"User is already a member of this business with role '{existing.role}'."
        )

    # Add member
    member = BusinessUser(
        business_id=business_id,
        user_id=user.id,
        role=invite.role
    )
    try:
        db.add(member)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User is already a member of this business."
        )

    return TeammateResponse(
        user_id=user.id,
        username=user.username,
        email=user.email,
        role=member.role
    )

@router.delete("/{business_id}/teammates/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_teammate(
    business_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    current_business: Business = Depends(get_current_business)
):
    """
    Removes a teammate from the business. Only Owner allowed.
    """
    if current_business.id != business_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
        
    if current_business.active_role != "Owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the Business Owner can remove teammates."
        )

    if current_business.owner_id == user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot remove yourself as the Owner. Transfer ownership first."
        )

    membership = db.query(BusinessUser).filter(
        BusinessUser.business_id == business_id,
        BusinessUser.user_id == user_id
    ).first()

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Teammate membership not found."
        )

    db.delete(membership)
    db.commit()
    return
