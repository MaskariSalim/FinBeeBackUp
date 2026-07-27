from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database.connection import get_db
from app.schemas.transaction_schema import FinancialSummaryResponse
from app.services.summary_service import SummaryService
from app.utils.security import get_current_user, get_current_business
from app.models.user import User
from app.models.business import Business

router = APIRouter(prefix="/summary", tags=["Summary"])

@router.get("", response_model=FinancialSummaryResponse)
def get_summary(
    db: Session = Depends(get_db), 
    current_business: Business = Depends(get_current_business)
):
    return SummaryService.calculate_summary(db, current_business)

