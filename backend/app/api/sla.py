"""SLA and Outbox management endpoints.

Exposes live SLA metrics calculated directly from the database and allows
operators to trigger evaluation scans and outbox batch publication.
"""

from typing import Any
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_membership, require_agent
from app.models.outbox import OutboxEvent
from app.models.user import User
from app.models import Membership
from app.services.sla_service import evaluate_all_active_slas, get_sla_metrics
from app.workers.outbox_publisher import publish_outbox_batch

router = APIRouter(prefix="/sla", tags=["sla"])


@router.get("/metrics")
def read_sla_metrics(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_agent),
    membership: Membership = Depends(get_current_membership),
) -> dict[str, Any]:
    """Return live calculated SLA compliance and response metrics."""
    return get_sla_metrics(db, membership.organization_id)


@router.post("/evaluate")
def trigger_sla_evaluation(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_agent),
    membership: Membership = Depends(get_current_membership),
) -> dict[str, Any]:
    """Scan open tickets, detect warnings/breaches, and trigger auto-escalation."""
    summary = evaluate_all_active_slas(db, organization_id=membership.organization_id)
    return {"message": "SLA evaluation completed", "summary": summary}


@router.get("/outbox/stats")
def read_outbox_stats(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_agent),
    membership: Membership = Depends(get_current_membership),
) -> dict[str, int]:
    """Return count of pending, published, and failed transactional outbox events."""
    scoped = db.query(OutboxEvent).filter(
        OutboxEvent.organization_id == membership.organization_id
    )
    pending = scoped.filter(OutboxEvent.status == "PENDING").count()
    published = scoped.filter(OutboxEvent.status == "PUBLISHED").count()
    failed = scoped.filter(OutboxEvent.status == "FAILED").count()
    total = scoped.count()
    return {
        "total": total,
        "pending": pending,
        "published": published,
        "failed": failed,
    }


@router.post("/outbox/publish-now")
def trigger_outbox_publish(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_agent),
    membership: Membership = Depends(get_current_membership),
) -> dict[str, Any]:
    """Manually flush pending outbox events to Kafka / event bus."""
    dispatched = publish_outbox_batch(db, organization_id=membership.organization_id)
    return {"message": "Outbox publish completed", "dispatched_count": dispatched}
