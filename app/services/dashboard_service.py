from sqlalchemy.orm import Session
from app.models.user import User
from app.models.business import Business
from app.schemas.transaction_schema import DashboardResponse, UserProfileResponse
from app.services.summary_service import SummaryService
from app.services.tax_service import TaxService
from app.services.transaction_service import TransactionService
from app.services.audit_service import AuditService

class DashboardService:
    @staticmethod
    def get_dashboard_data(db: Session, user: User, business: Business) -> DashboardResponse:
        summary = SummaryService.calculate_summary(db, business)
        tax = TaxService.calculate_tax_summary(db, business)
        recent_transactions = TransactionService.get_transactions(db, business_id=business.id, skip=0, limit=10)
        audit_flags = AuditService.get_audit_flags(db, business_id=business.id, limit=10)
        
        # Format user profile
        user_profile = UserProfileResponse.from_orm(user)

        return DashboardResponse(
            summary=summary,
            tax=tax,
            recent_transactions=recent_transactions,
            audit_flags=audit_flags,
            user_profile=user_profile
        )

