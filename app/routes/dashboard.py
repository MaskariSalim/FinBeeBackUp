from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database.connection import get_db
from app.schemas.transaction_schema import DashboardResponse
from app.services.dashboard_service import DashboardService
from app.utils.security import get_current_user, get_current_business
from app.models.user import User
from app.models.business import Business

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])

@router.get("", response_model=DashboardResponse)
def get_dashboard(
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_user),
    current_business: Business = Depends(get_current_business)
):
    return DashboardService.get_dashboard_data(db, current_user, current_business)

