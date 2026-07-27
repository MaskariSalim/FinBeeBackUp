from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List
from app.database.connection import get_db
from app.schemas.transaction_schema import TransactionCreate, TransactionResponse
from app.services.transaction_service import TransactionService
from app.utils.security import get_current_user, get_current_business
from app.models.user import User
from app.models.business import Business

router = APIRouter(prefix="/transactions", tags=["Transactions"])

@router.post("", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
def create_transaction(
    transaction_data: TransactionCreate, 
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_user),
    current_business: Business = Depends(get_current_business)
):
    # Role checks: Auditor cannot write
    if current_business.active_role == "Auditor":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Auditors are restricted to read-only access."
        )

    return TransactionService.create_transaction(
        db, transaction_data, current_user, business_id=current_business.id
    )

@router.get("", response_model=List[TransactionResponse])
def get_transactions(
    skip: int = 0, 
    limit: int = 100, 
    db: Session = Depends(get_db), 
    current_business: Business = Depends(get_current_business)
):
    return TransactionService.get_transactions(db, business_id=current_business.id, skip=skip, limit=limit)

@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(
    transaction_id: int, 
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_user),
    current_business: Business = Depends(get_current_business)
):
    # Role checks: Owner and Accountant can delete. Auditor and Staff cannot.
    if current_business.active_role in ["Auditor", "Staff"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Deletions blocked. Users with role '{current_business.active_role}' cannot delete transactions."
        )

    success = TransactionService.delete_transaction(db, transaction_id, current_business.id, current_user)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Transaction with ID {transaction_id} not found."
        )
    return

