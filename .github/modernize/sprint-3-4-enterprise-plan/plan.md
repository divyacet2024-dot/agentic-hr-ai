# Implementation Plan: Sprint 3 and Sprint 4 Enterprise Readiness

**Project**: Agentic HR AI

## Technical Framework

- **Language**: Python (backend); TypeScript/React frontend
- **Frameworks**: FastAPI, SQLAlchemy, Next.js
- **Database/migrations**: SQLAlchemy; Alembic configured in `backend/alembic.ini`
- **Current integration boundary**: `backend/services/calendar_provider.py`
- **Current auth boundary**: `backend/api/auth.py` and `backend/auth/`

## Overview

Deliver the explicitly requested Sprint 3 identity and Sprint 4 enterprise
capabilities as additive, tenant-aware extensions to the current application.
Preserve existing APIs and recruitment behavior where practical. The existing
auth service and refresh-session manager currently use in-memory state;
`backend/tenancy/` and migration `20261206_0005` already introduce tenant
scoping and audit tables; the Google calendar provider currently handles
calendar event creation. These are starting points, not proof of durable
identity/provider integrations.

The implementation must provide explicit `disabled` or `unconfigured` status
for providers lacking credentials. Automated tests use mocks and must not
require Microsoft or Google accounts, network access, or deployed cloud
resources. No actual provider connection or cloud deployment is claimed by
this plan.

### Sprint 3 — Identity and access foundation

- Add Microsoft Entra and Google OIDC sign-in, tenant-aware user provisioning,
  a defined role/permission taxonomy, durable refresh/session lifecycle, and
  security-relevant audit events.
- Preserve tenant boundaries across identity, existing tenant-scoped data, and
  authorization. Treat tenant identity as verified identity/provider data;
  never let an untrusted request header override a user's tenant.

### Sprint 4 — Integrations and operational readiness

- Add Microsoft Graph and Google Gmail/Calendar/availability operations behind
  provider interfaces, with credential renewal, bounded retry/rate-limit
  handling, consistent errors, audit events, and mock coverage.
- Add structured logs, OpenTelemetry traces, Prometheus metrics, security
  controls/configuration validation, and an HR decision-support council that
  can explain but cannot change deterministic candidate scores.

## Repository Context and File-Level Touchpoints

- Auth: `backend/api/auth.py`, `backend/auth/auth_service.py`,
  `backend/auth/session_manager.py`, `backend/auth/role_manager.py`,
  `backend/auth/config.py`, and `backend/auth/middleware.py`. User and session
  objects are currently dataclasses in `backend/auth/models.py`; the service
  and session manager are in-memory.
- Tenancy/audit: `backend/tenancy/`, `backend/models/audit.py`,
  `backend/services/audit_service.py`, and
  `backend/migrations/versions/20261206_0005_tenancy_and_audit.py`.
- Provider integration: `backend/services/calendar_provider.py` provides
  mock and Google calendar implementations; `backend/api/integrations.py`
  and `backend/connectors/` are existing integration surfaces.
- Application wiring/settings: `backend/main.py`, `backend/config.py`,
  `backend/requirements.txt`, `backend/.env.example`, root `.env.example`,
  `docker-compose.yml`, and `.github/workflows/ci.yml`.
- Hiring/scoring: `backend/agents/agentic_orchestrator.py`,
  `backend/services/deterministic_scorer.py`, and
  `backend/services/ai_scorer.py`. The existing council is narrative-only by
  contract and the deterministic scorer owns the score.
- Frontend sign-in: `frontend/app/login/page.tsx`,
  `frontend/contexts/AuthContext.tsx`, and
  `frontend/services/authenticatedFetch.ts`.
- Existing tests include `backend/tests/test_auth.py`,
  `backend/tests/test_tenancy_deterministic_scoring_and_audit.py`, and
  `backend/tests/test_careers_mailbox_provider.py`.

All implementation must inspect and preserve the existing worktree changes in
these files. Extend or adapt these locations only after reconciling with their
current contents; do not reset, replace, or silently discard user changes.

## Migration Impact Summary

| Area | Existing state | Sprint outcome | External credentials |
|---|---|---|---|
| Identity | In-memory auth/session services | Tenant-aware OIDC and persistence | Entra and Google app registrations |
| Microsoft | No Graph provider established here | Mail, calendar, Teams, availability, profile | Graph scopes and consent |
| Google | Calendar event provider exists | OIDC, Gmail, Calendar, availability | OAuth client and consent |
| Operations | Health and audit foundations exist | Logs, traces, metrics, security controls | Telemetry backend optional |
| Hiring council | Deterministic score plus narrative exists | Council remains score-independent | AI model key optional |

## Prerequisites and External Configuration

- Microsoft Entra application registration: tenant/directory policy, client ID,
  client secret or certificate supplied through the deployment secret store,
  redirect URI, issuer/authority configuration, and admin consent for the
  selected Microsoft Graph delegated/application scopes.
- Google OAuth application registration: client ID, secret in a secret store,
  exact redirect URIs, and consented OpenID Connect plus Gmail/Calendar scopes.
- A production database and encryption key/configuration for durable sessions
  and provider refresh credentials. Never commit actual credentials or tokens.
- Deployment owner to choose allowed origins, callback URLs, token/session
  lifetimes, rate-limit policy, and a telemetry export destination.

Until these are configured, login/provider capability checks must report
`unconfigured` (or explicitly disabled), and mock-based tests remain runnable.
Do not treat `.env.example`, local `docker-compose.yml`, or successful mocks as
evidence of tenant consent, live Microsoft/Google access, or cloud deployment.

## Delivery Sequence and Boundaries

Implement the tasks in `.metadata/tasks.json` in order. The sequence first
establishes durable tenant-aware identity, then provider operations,
observability, the decision-support council, and final security/configuration
and operating documentation. The security task also checks backend and
frontend dependencies for known vulnerabilities and addresses confirmed
findings with compatible patched versions or documents a reasoned deferral.
Keep new tables tenant-scoped and migrations additive from the verified
Alembic head; document any required backfill or manual production constraint
change before rollout. Do not change the deterministic scoring formula or
introduce autonomous hiring agents.

## Acceptance and Validation

- Existing backend tests continue to pass alongside focused new unit and
  mock-provider tests; tests must not require live third-party credentials.
- Migration tests exercise a fresh schema and an upgrade from the existing
  migration head, including tenant scoping and rollback expectations where
  safe. Do not run migrations against a production database as part of this
  plan.
- Negative tests cover invalid/missing OIDC state, tenant mismatch, refresh
  replay/revocation, denied permissions, provider-disabled state, provider
  errors/rate limits, CSRF, and rate limiting.
- A council test supplies a deliberately conflicting model score and proves
  the returned score remains the deterministic scorer's value.
- Document which checks are mock/local-only and which require credentials,
  configured services, and operator approval. Do not report unrun checks as
  passed.

## Open Questions & Questionnaire

- [ ] Confirm the production Entra tenant/authority model and whether users
  may sign in from one organization or multiple organizations.
- [ ] Provide the authorized Graph scopes/consent model and app registration
  owner before enabling live Graph operations.
- [ ] Provide Google OAuth client registration, consented scopes, and deployed
  callback URLs before enabling Google sign-in or Gmail/Calendar operations.
- [ ] Select the production secret store, session database, telemetry
  destination, and deployment-specific origins/URLs.

No live credentials or cloud resources were provided; planning assumes these
remain deployment prerequisites rather than values to invent or commit.
