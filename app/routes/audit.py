from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from typing import List
from app.database.connection import get_db
from app.schemas.transaction_schema import AuditFlagResponse
from app.services.audit_service import AuditService
from app.utils.security import get_current_user, get_current_business
from app.models.user import User
from app.models.business import Business

router = APIRouter(prefix="/audit", tags=["Audit"])

@router.get("/flags", response_model=List[AuditFlagResponse])
def get_audit_flags(limit: int = 50, db: Session = Depends(get_db), current_business: Business = Depends(get_current_business)):
    return AuditService.get_audit_flags(db, business_id=current_business.id, limit=limit)
