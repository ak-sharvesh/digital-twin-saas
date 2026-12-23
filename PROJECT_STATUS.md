# Project Status — Phase 3

## Phase 1 — Complete

- JWT registration/login/profile, bcrypt password hashing, SQLAlchemy models, and tenant-isolated factory line configuration.
- Tick-based simulation, production event persistence, disruption effects/expiry, and status summaries.
- Existing Supabase factory-line mappings are preserved: Python `user_id` maps to database `owner_id`, and Python `stations` maps to JSON `config`.
- Existing tables and records were not dropped, recreated, or reset.

## Phase 2 — Complete

- Scheduler, Quality, Maintenance, and Coordinator agents. Python calculates numerical summaries; Groq only produces recommendations.
- Authenticated agent endpoints and tenant-scoped saved report history.
- Secure API key creation, hash-only persistence, one-time plaintext display, listing, and revocation.
- API-key public status endpoint, 30/minute keyed limiter with IP fallback, UTC daily usage, quotas, and shared Free/Pro limits.
- Additive idempotent API-key prefix migration. Existing usage counter columns and plan entitlement mapping are reused.

## Phase 3 — Implemented and locally verified

- Responsive HTML/CSS/vanilla-JavaScript dashboard with signup/login/logout, lines and stations, simulation, disruptions, agents/history, API keys, usage/plan, and account views.
- Dashboard calls the existing API shapes and uses a single authenticated request helper. JWT is held in tab-scoped `sessionStorage`; plaintext API keys are not persisted in browser storage.
- Added tenant-scoped `GET /lines/{line_id}/agents/reports` because the existing API had no report-history endpoint.
- FastAPI conditionally mounts `static/`; `/` redirects to `/static/index.html`. Existing `/health` response and all prior routers remain intact.
- Added Render Blueprint and Python 3.11.9 pin. No deployment was performed.
- The project's original guide was not found in the workspace, so Phase 3 work follows the supplied brief and inspected endpoint contracts.

## Files created

- `static/index.html`
- `static/styles.css`
- `static/app.js`
- `tests/test_phase3.py`
- `.python-version`
- `render.yaml`

## Files modified

- `main.py` — static mount and dashboard redirect; prior routers, middleware, and startup are preserved.
- `routes_agents.py`, `schemas.py` — tenant-scoped report history response and endpoint.
- `tests/test_phase2.py` — report-history ownership and quota regression coverage.
- `README.md` — Phase 3 features, setup, deployment, plans, and limitations.
- `PROJECT_STATUS.md` — current phase status and validation record.

The private `.env` was not read or modified. `.env.example` remains placeholder-only and `.gitignore` excludes `.env`, virtual environments, caches, and local databases.

## Tests and local verification

- `python -m compileall -q .` — passed.
- `python -m pytest -q` — **18 passed**, one Starlette/httpx deprecation warning.
- `node --check static/app.js` — passed.
- Uvicorn started with configured Supabase startup; `GET /` returned 302 to `/static/index.html`; dashboard HTML, JS, `/health`, and `/docs` returned 200.
- The static assets were verified through HTTP and the dashboard/root behavior through the isolated test database.
- No live Groq call was made. No Phase 3 database migration was needed.
- Browser automation was unavailable (Playwright/Selenium are not installed), so interactive browser end-to-end behavior remains unverified.

## Deployment readiness and remaining manual actions

- Render configuration is prepared in `render.yaml`; deployment has **not** been completed or verified.
- Connect the repository to Render as a Blueprint, provide private `DATABASE_URL`, `SECRET_KEY`, and Groq configuration in Render's environment settings, deploy, then verify the public `/`, `/docs`, and `/health` URLs.
- Do not commit `.env`. Render free web services spin down after inactivity; the first request after sleeping can take longer.

## Known limitations

- SlowAPI's default in-memory store is process-local; multiple workers or service instances require shared rate-limit storage.
- Free/Pro are internal entitlements; billing or self-service upgrades are not implemented.
- `/health` is the existing process health response and does not check database connectivity.
- Groq recommendations require valid provider credentials and network access.
