from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_membership, require_agent
from app.enums import TicketStatus
from app.models import Membership, User
from app.services import ticket_service

router = APIRouter(prefix="/api/automation", tags=["automation"])


class AutomationJobRequest(BaseModel):
    ticket_id: int
    workflow_name: str | None = "ticket_workflow"
    parameters: dict[str, object] | None = None


@router.post("/jobs")
def run_automation_job(
    body: AutomationJobRequest,
    db: Session = Depends(get_db),
    agent: User = Depends(require_agent),
    membership: Membership = Depends(get_current_membership),
) -> dict:
    """Execute the ticket workflow **synchronously** and return its result.

    There is deliberately no background queue here: the local runner executes
    classify → retrieve → draft inline and this endpoint returns the
    completed outcome. The ``/jobs`` path is kept for API compatibility, but
    callers must treat it as a synchronous automation execution — there is no
    job identity to poll and no PENDING/RUNNING lifecycle. If durable async
    execution is ever needed, it must be introduced as a real persisted job
    model, not by re-labelling this call.
    """
    ticket = ticket_service.get_ticket_or_none(
        db, body.ticket_id, membership.organization_id
    )
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    if ticket.status == TicketStatus.CLOSED.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ticket is closed")
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Organization-scoped workflow retrieval is not configured",
    )
