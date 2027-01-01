from fastapi import APIRouter, Depends

from app.deps import get_current_membership, require_agent
from app.models import Membership
from app.schemas import DashboardStats
from app.services import ticket_service
from sqlalchemy.orm import Session

from app.database import get_db

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/stats", response_model=DashboardStats)
def stats(
    db: Session = Depends(get_db),
    agent=Depends(require_agent),
    membership: Membership = Depends(get_current_membership),
) -> DashboardStats:
    return DashboardStats(**ticket_service.get_stats(db, membership.organization_id))
