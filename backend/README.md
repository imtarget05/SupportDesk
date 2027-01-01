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

The checkout started at `4e0a9e85e4e53a7be10c83a18e95cb3a0da730ef`;
GitHub's default `main` was `7081f59507cacf522e9349a7146d1c6e78c46918`.
No root `AGENTS.md` was present on `main`. The first `pytest -q` baseline
attempt could not start because `pytest` was not installed. After installing
the documented backend requirements into an isolated environment, the
baseline auth/ticket command
`pytest -q tests/test_auth_register.py tests/test_auth_bootstrap.py tests/test_tickets.py`
passed: **30 passed**.

The tenant and adjacent regression command was run from `backend/`:

```bash
/tmp/supportdesk-venv/bin/pytest -q \
  tests/test_tenant_isolation.py tests/test_auth.py \
  tests/test_auth_register.py \
  tests/test_auth_bootstrap.py tests/test_tickets.py \
  tests/test_ticket_endpoint_gaps.py tests/test_ai_endpoints.py \
  tests/test_ai_usage.py tests/test_budget_cap.py tests/test_tools.py \
  tests/test_mcp_server.py tests/test_metrics.py tests/test_workflows.py \
  tests/test_outbox_kafka_sla.py tests/test_retrieval.py tests/test_tracing.py
```

Result: **196 passed**. The tenant regression also verifies that recent AI
traces and spend metrics exclude another organization's ticket. Python
`compileall` and `git diff --check` also passed.

An initial full `/tmp/supportdesk-venv/bin/pytest -q` run did not complete:
after about nine minutes it was still at 17%, had displayed two failures and
one skip, and was stopped without a final report. The global budget-metrics
failure was fixed and is covered by the tenant regression; the other failure
was not identified in that incomplete run. A subsequent verbose full run
passed through 27% (including the budget tests) but stalled in
`tests/test_graph_workflow.py::TestTicketProcessingGraph::test_process_ticket_classification`
while loading the local knowledge-base embedding model, and was stopped.
Therefore no full-suite pass is claimed; investigate the remaining failure and
resolve the model-loading stall before treating this as a release candidate.

Migration verification used SQLite with a synthetic pre-tenant user, ticket,
and outbox event. These commands created the old schema and then applied the
new migration:

```bash
DATABASE_URL=sqlite:////tmp/supportdesk-legacy-migration.db \
  ALEMBIC_MIGRATE=true /tmp/supportdesk-venv/bin/alembic upgrade e4b82c5f1a30
DATABASE_URL=sqlite:////tmp/supportdesk-legacy-migration.db python - <<'PY'
import sqlite3

db = sqlite3.connect("/tmp/supportdesk-legacy-migration.db")
db.executescript("""
INSERT INTO users (name, email, password_hash, role)
VALUES ('Synthetic Customer', 'migration@example.test', NULL, 'customer');
INSERT INTO tickets (customer_id, subject, description, category, priority, status)
VALUES (1, 'Synthetic ticket', 'Migration verification only', 'unknown',
        'normal', 'OPEN');
INSERT INTO outbox_events (event_id, event_type, aggregate_type, aggregate_id,
                           payload, status, retry_count)
VALUES ('synthetic-event', 'ticket.created', 'ticket', '1', '{}', 'PENDING', 0);
""")
db.commit()
db.close()
PY
DATABASE_URL=sqlite:////tmp/supportdesk-legacy-migration.db \
  ALEMBIC_MIGRATE=true /tmp/supportdesk-venv/bin/alembic upgrade head
```

The verification query returned `legacy`, role `customer`, and organization
ID `1` for the migrated membership, ticket, and outbox row. A fresh SQLite
`alembic upgrade head` also completed. No staging deployment or real
integration was exercised.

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
