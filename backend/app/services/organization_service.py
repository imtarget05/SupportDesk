import uuid

from sqlalchemy.orm import Session

from app.models import Membership, Organization, User

LEGACY_ORGANIZATION_SLUG = "legacy"


def create_organization(db: Session, name: str) -> Organization:
    organization = Organization(
        name=name[:120],
        slug=f"workspace-{uuid.uuid4().hex}",
    )
    db.add(organization)
    db.flush()
    return organization


def get_legacy_organization(db: Session) -> Organization:
    organization = (
        db.query(Organization)
        .filter(Organization.slug == LEGACY_ORGANIZATION_SLUG)
        .first()
    )
    if organization is None:
        organization = Organization(name="Legacy workspace", slug=LEGACY_ORGANIZATION_SLUG)
        db.add(organization)
        db.flush()
    return organization


def add_membership(
    db: Session,
    *,
    organization: Organization,
    user: User,
    role: str | None = None,
) -> Membership:
    membership = Membership(
        organization_id=organization.id,
        user_id=user.id,
        role=role or user.role,
        is_active=True,
    )
    db.add(membership)
    db.flush()
    return membership


def get_active_membership(db: Session, user: User) -> Membership | None:
    memberships = (
        db.query(Membership)
        .filter(Membership.user_id == user.id, Membership.is_active.is_(True))
        .all()
    )
    if len(memberships) != 1 or memberships[0].role != user.role:
        return None
    return memberships[0]
