# SupportDesk Backend

FastAPI + SQLAlchemy backend. See `../docs/spec.md` for the product spec.

## Run locally

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m app.seed          # demo data (agent@supportdesk.dev / agent1234)
uvicorn app.main:app --reload
```

- API docs: http://localhost:8000/docs
- SQLite by default (`supportdesk.db`); set `DATABASE_URL` for PostgreSQL.

## Tests

```bash
pytest   # no API keys or external services needed
```

## Notes

- Auth: JWT bearer; passwords hashed with PBKDF2-HMAC-SHA256 (stdlib).
- Ticket lifecycle is a backend-enforced state machine (`app/services/state_machine.py`).
- AI runs in `stub` mode by default (`AI_PROVIDER=stub`); real provider wiring lands in the AI phase.

## Stage-1 tenant boundary

Organizations and memberships provide the tenant boundary. The request context
is derived from the authenticated user's single active membership; organization
IDs supplied by a caller are not used to authorize ticket access. A missing,
inactive, role-mismatched, or ambiguous membership fails closed. Ticket
creation, listing, detail, messages, assignment, transitions, audit reads,
dashboard/SLA queries, AI ticket access, similar-ticket retrieval, and durable
AI trace reads are organization-scoped. The migration puts all pre-existing
users, tickets, and outbox rows in one `legacy` workspace because the old
single-tenant schema contains no trustworthy organization mapping.

Self-registration creates a new isolated workspace for that account. Workspace
membership invitations and agent onboarding are not implemented; bootstrap
agents remain in `legacy`. Anonymous intake is routed only to `legacy`, not to
an organization selected by the request. Until an organization-specific
intake/onboarding flow exists, this is a demo boundary, not a production SaaS
onboarding design.

Unscoped features fail closed: knowledge-base ingestion/search, automation
jobs, ticket workflow endpoints, global in-memory metrics, and ticket lookups
through unauthenticated MCP have no organization partition and return an
unavailable result or no ticket matches. Ticket workflow endpoints return
503 until retrieval is partitioned. The internal outbox worker remains
privileged and processes events tagged with their organization; the HTTP
publish-now operation is scoped to the agent's workspace.

### Verification evidence and remaining gates

Use the isolated backend suite and migration commands documented above (the
repository's backend test command is `pytest -q`). Record the exact result for
the test run and migration against synthetic data before relying on this
foundation; no staging deployment or real integration was exercised here.
The baseline checkout was `4e0a9e85e4e53a7be10c83a18e95cb3a0da730ef`; GitHub's
default `main` branch was `7081f59507cacf522e9349a7146d1c6e78c46918`. The first
baseline test attempt could not run because `pytest` was not installed.

Follow-on production gates:

- Add workspace invites, membership selection for multi-workspace users, agent
  onboarding, and tenant-specific public intake/domain routing.
- Partition knowledge ingestion, retrieval, automation, and durable workflow
  execution; verify Temporal persistence and event handling in staging.
- Define personal-data redaction, retention, deletion, and access controls for
  AI traces, audit details, email, and event payloads.
- Apply and verify the migration using a staging backup and synthetic
  cross-tenant probes; test deployment rollback and operations before any
  production claim.
