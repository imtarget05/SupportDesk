"""Add organizations and memberships; backfill current rows into legacy workspace.

Revision ID: 0b2f6d8a1c43
Revises: e4b82c5f1a30
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0b2f6d8a1c43"
down_revision: Union[str, Sequence[str], None] = "e4b82c5f1a30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_organizations_slug", "organizations", ["slug"], unique=True)
    op.create_table(
        "memberships",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.UniqueConstraint(
            "organization_id", "user_id", name="uq_membership_organization_user"
        ),
    )
    op.create_index("ix_memberships_organization_id", "memberships", ["organization_id"])
    op.create_index("ix_memberships_user_id", "memberships", ["user_id"])

    op.add_column("tickets", sa.Column("organization_id", sa.Integer(), nullable=True))
    op.create_index("ix_tickets_organization_id", "tickets", ["organization_id"])

    connection = op.get_bind()
    connection.execute(
        sa.text(
            "INSERT INTO organizations (name, slug, created_at, updated_at) "
            "VALUES ('Legacy workspace', 'legacy', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
    )
    organization_id = connection.execute(
        sa.text("SELECT id FROM organizations WHERE slug = 'legacy'")
    ).scalar_one()
    connection.execute(
        sa.text(
            "INSERT INTO memberships (organization_id, user_id, role, is_active, created_at, updated_at) "
            "SELECT :organization_id, id, role, :is_active, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP FROM users"
        ),
        {"organization_id": organization_id, "is_active": True},
    )
    connection.execute(
        sa.text("UPDATE tickets SET organization_id = :organization_id"),
        {"organization_id": organization_id},
    )
    with op.batch_alter_table("tickets") as batch:
        batch.alter_column("organization_id", existing_type=sa.Integer(), nullable=False)
        batch.create_foreign_key(
            "fk_tickets_organization_id_organizations",
            "organizations",
            ["organization_id"],
            ["id"],
        )
        batch.create_foreign_key(
            "fk_tickets_customer_membership",
            "memberships",
            ["organization_id", "customer_id"],
            ["organization_id", "user_id"],
        )
        batch.create_foreign_key(
            "fk_tickets_assignee_membership",
            "memberships",
            ["organization_id", "assignee_id"],
            ["organization_id", "user_id"],
        )

    op.add_column(
        "outbox_events",
        sa.Column("organization_id", sa.Integer(), nullable=True),
    )
    op.create_index(
        "ix_outbox_events_organization_id", "outbox_events", ["organization_id"]
    )
    connection.execute(
        sa.text("UPDATE outbox_events SET organization_id = :organization_id"),
        {"organization_id": organization_id},
    )
    with op.batch_alter_table("outbox_events") as batch:
        batch.alter_column("organization_id", existing_type=sa.Integer(), nullable=False)
        batch.create_foreign_key(
            "fk_outbox_events_organization_id_organizations",
            "organizations",
            ["organization_id"],
            ["id"],
        )


def downgrade() -> None:
    op.drop_index("ix_outbox_events_organization_id", table_name="outbox_events")
    with op.batch_alter_table("outbox_events") as batch:
        batch.drop_constraint(
            "fk_outbox_events_organization_id_organizations", type_="foreignkey"
        )
        batch.drop_column("organization_id")
    op.drop_index("ix_tickets_organization_id", table_name="tickets")
    with op.batch_alter_table("tickets") as batch:
        batch.drop_constraint("fk_tickets_assignee_membership", type_="foreignkey")
        batch.drop_constraint("fk_tickets_customer_membership", type_="foreignkey")
        batch.drop_constraint("fk_tickets_organization_id_organizations", type_="foreignkey")
        batch.drop_column("organization_id")
    op.drop_index("ix_memberships_user_id", table_name="memberships")
    op.drop_index("ix_memberships_organization_id", table_name="memberships")
    op.drop_table("memberships")
    op.drop_index("ix_organizations_slug", table_name="organizations")
    op.drop_table("organizations")
