from app.models import AICallTrace, Membership, Ticket, User
from app.security import hash_password
from app.services.organization_service import add_membership, create_organization
from app.services.retrieval_service import find_similar_tickets
from app.services.ticket_service import get_ticket_or_none
from tests.conftest import create_ticket, login


def _create_workspace_user(db, *, name: str, email: str, role: str):
    organization = create_organization(db, name)
    user = User(name=name, email=email, role=role, password_hash=hash_password("unused"))
    db.add(user)
    db.flush()
    add_membership(db, organization=organization, user=user)
    db.commit()
    return organization, user


def test_registration_derives_an_isolated_workspace(client, db_session, agent_headers):
    registered = client.post(
        "/api/auth/register",
        json={"name": "Workspace Customer", "email": "new-tenant@example.test", "password": "customer-password"},
    )
    assert registered.status_code == 201
    headers = {"Authorization": "Bearer " + registered.json()["access_token"]}

    created = client.post(
        "/api/tickets",
        headers=headers,
        json={
            "subject": "Private workspace ticket",
            "description": "A private ticket in the new workspace.",
            "organization_id": 1,
        },
    )
    assert created.status_code == 201
    ticket_id = created.json()["id"]
    ticket = db_session.query(Ticket).filter(Ticket.id == ticket_id).one()
    membership = (
        db_session.query(Membership)
        .filter(Membership.user_id == registered.json()["user"]["id"])
        .one()
    )
    assert ticket.organization_id == membership.organization_id

    assert client.get("/api/tickets", headers=headers).json()["total"] == 1
    assert client.get(f"/api/tickets/{ticket_id}", headers=agent_headers).status_code == 404
    assert client.get("/api/tickets", headers=agent_headers).json()["total"] == 0


def test_ticket_idor_and_mutations_are_scoped_to_membership(
    client, db_session, agent_headers, customer_headers
):
    tenant_a_ticket_id = create_ticket(
        client, headers=customer_headers, subject="Tenant A private"
    ).json()["id"]
    organization_b, customer_b = _create_workspace_user(
        db_session,
        name="Tenant B",
        email="tenant-b@example.test",
        role="customer",
    )
    agent_b_org = organization_b
    agent_b = User(
        name="Tenant B Agent",
        email="tenant-b-agent@example.test",
        role="agent",
        password_hash=hash_password("unused"),
    )
    db_session.add(agent_b)
    db_session.flush()
    add_membership(db_session, organization=agent_b_org, user=agent_b)
    db_session.commit()
    headers_b = login(client, customer_b.email, "unused")
    agent_headers_b = login(client, agent_b.email, "unused")

    own_ticket = create_ticket(
        client, headers=headers_b, subject="Tenant B ticket"
    ).json()
    db_session.add_all(
        [
            AICallTrace(
                request_id="tenant-a-trace",
                ticket_id=tenant_a_ticket_id,
                operation="triage",
                provider="stub",
                model="stub",
                prompt_tokens=1,
                completion_tokens=1,
                cost_usd=1.0,
                usage_estimated=False,
                latency_ms=1,
                outcome="ok",
            ),
            AICallTrace(
                request_id="tenant-b-trace",
                ticket_id=own_ticket["id"],
                operation="triage",
                provider="stub",
                model="stub",
                prompt_tokens=1,
                completion_tokens=1,
                cost_usd=2.0,
                usage_estimated=False,
                latency_ms=1,
                outcome="ok",
            ),
        ]
    )
    db_session.commit()

    assert client.get("/api/tickets", headers=headers_b).json()["items"][0]["id"] == own_ticket["id"]
    assert client.get("/api/tickets", headers=agent_headers_b).json()["total"] == 1
    assert client.get("/api/dashboard/stats", headers=agent_headers_b).json()["total"] == 1
    assert client.get("/sla/metrics", headers=agent_headers_b).json()["total_tickets"] == 1
    assert client.get("/sla/outbox/stats", headers=agent_headers_b).json()["total"] == 1
    traces = client.get("/api/metrics/ai/recent", headers=agent_headers_b).json()["items"]
    assert [trace["ticket_id"] for trace in traces] == [own_ticket["id"]]
    metrics = client.get("/api/metrics/ai", headers=agent_headers_b).json()
    assert metrics["total_calls"] == 1
    assert metrics["budget"]["month_to_date_usd"] == 2.0
    assert client.get(f"/api/tickets/{tenant_a_ticket_id}", headers=headers_b).status_code == 404
    assert client.post(
        f"/api/tickets/{tenant_a_ticket_id}/messages",
        headers=agent_headers_b,
        json={"content": "cross-tenant write"},
    ).status_code == 404
    assert client.get(
        f"/api/tickets/{tenant_a_ticket_id}/audit", headers=agent_headers_b
    ).status_code == 404
    assert client.patch(
        f"/api/tickets/{tenant_a_ticket_id}",
        headers=agent_headers_b,
        json={"priority": "high"},
    ).status_code == 404
    assert client.post(
        f"/api/tickets/{tenant_a_ticket_id}/assign",
        headers=agent_headers_b,
        json={"assignee_id": agent_b.id},
    ).status_code == 404
    assert client.post(
        f"/api/tickets/{tenant_a_ticket_id}/assign",
        headers=agent_headers,
        json={"assignee_id": agent_b.id},
    ).status_code == 404
    assert client.post(
        f"/api/tickets/{tenant_a_ticket_id}/ai/analyze",
        headers=agent_headers_b,
    ).status_code == 404
    assert client.get(
        f"/api/tickets/{tenant_a_ticket_id}/similar",
        headers=agent_headers_b,
    ).status_code == 404
    assert client.post(
        f"/api/tickets/{tenant_a_ticket_id}/ai/suggest",
        headers=agent_headers_b,
    ).status_code == 404
    assert client.post(
        "/api/automation/jobs",
        headers=agent_headers_b,
        json={"ticket_id": tenant_a_ticket_id},
    ).status_code == 404
    assert (
        db_session.query(Ticket)
        .filter(Ticket.id == tenant_a_ticket_id, Ticket.organization_id == organization_b.id)
        .first()
        is None
    )
    assert get_ticket_or_none(db_session, tenant_a_ticket_id, organization_b.id) is None


def test_inactive_or_role_mismatched_membership_fails_closed(
    client, db_session, customer_user, customer_headers
):
    ticket_id = create_ticket(client, headers=customer_headers).json()["id"]
    membership = (
        db_session.query(Membership)
        .filter(Membership.user_id == customer_user.id)
        .one()
    )
    membership.is_active = False
    db_session.commit()
    assert client.get(f"/api/tickets/{ticket_id}", headers=customer_headers).status_code == 403


def test_membership_role_mismatch_fails_closed(
    client, db_session, customer_user, customer_headers
):
    membership = (
        db_session.query(Membership)
        .filter(Membership.user_id == customer_user.id)
        .one()
    )
    membership.role = "agent"
    db_session.commit()
    assert client.get("/api/tickets", headers=customer_headers).status_code == 403


def test_ambiguous_multiple_memberships_fail_closed(
    client, db_session, customer_user, customer_headers
):
    organization = create_organization(db_session, "Second workspace")
    add_membership(db_session, organization=organization, user=customer_user)
    db_session.commit()
    assert client.get("/api/tickets", headers=customer_headers).status_code == 403


def test_retrieval_and_ticket_service_helpers_are_tenant_scoped(
    client, db_session, customer_headers
):
    own_id = create_ticket(client, headers=customer_headers, subject="Same issue").json()["id"]
    organization_b, customer_b = _create_workspace_user(
        db_session,
        name="Other workspace",
        email="other@example.test",
        role="customer",
    )
    other_id = create_ticket(
        client,
        headers=login(client, customer_b.email, "unused"),
        subject="Same issue",
    ).json()["id"]
    own = db_session.query(Ticket).filter(Ticket.id == own_id).one()
    other = db_session.query(Ticket).filter(Ticket.id == other_id).one()
    other.status = "resolved"
    db_session.commit()

    similar_ids = {
        row["ticket_id"]
        for row in find_similar_tickets(db_session, own, min_similarity=-1)
    }
    assert other_id not in similar_ids
    assert (
        db_session.query(Ticket)
        .filter(Ticket.id == own_id, Ticket.organization_id == organization_b.id)
        .first()
        is None
    )

