# Foundry Twin â€” Industrial Digital Twin SaaS

Foundry Twin is a multi-tenant industrial operations backend and web dashboard. Customers configure factory lines, simulate production, model disruptions, review AI recommendations, and monitor API and plan usage.

## Architecture and stack

- FastAPI serves the JSON API and the static dashboard in `static/`.
- SQLAlchemy models preserve the current Supabase schema, including `factory_lines.owner_id` and `factory_lines.config`.
- `schema_migrations.py` contains additive, idempotent migrations. Startup never drops or recreates existing tables.
- Groq is used only to write recommendations. Python calculates all production, defect, maintenance, and usage metrics.
- JWT protects the dashboard API. API keys protect the public status endpoint; only SHA-256 key hashes are stored.
- SlowAPI enforces 30 requests per minute per API key (or client IP if no key is supplied).
- Tests use isolated in-memory SQLite and mock Groq; they do not use Supabase.

Stack: Python 3.11, FastAPI, Uvicorn, SQLAlchemy, PostgreSQL/Supabase, Pydantic, python-jose, Passlib/bcrypt, Groq, SlowAPI, and vanilla HTML/CSS/JavaScript.

## Project structure

```text
.
â”œâ”€â”€ main.py                 FastAPI app, router registration, static UI, health route
â”œâ”€â”€ routes_*.py             Authentication, lines, simulation, disruptions, agents, keys, usage
â”œâ”€â”€ agents.py               Groq-backed recommendations and deterministic agent inputs
â”œâ”€â”€ agents_plus.py          Additional agent coordination helpers
â”œâ”€â”€ auth.py, apikeys.py     JWT and API-key authentication helpers
â”œâ”€â”€ database.py             SQLAlchemy engine and session setup
â”œâ”€â”€ models.py, schemas.py   Database models and API request/response schemas
â”œâ”€â”€ schema_migrations.py    Additive idempotent schema migration routines
â”œâ”€â”€ simulation.py, usage.py Production simulation and usage accounting
â”œâ”€â”€ static/                 Browser dashboard HTML, CSS, and JavaScript
â”œâ”€â”€ tests/                  API, behavior, and dashboard route tests
â”œâ”€â”€ render.yaml             Render Blueprint configuration
â”œâ”€â”€ requirements.txt        Python dependencies
â””â”€â”€ .env.example            Placeholder configuration template
```

## Features

- JWT registration, login, and profile.
- Tenant-scoped factory line create/list/retrieve/update/delete.
- Tick-based production simulation and disruption injection/history.
- Scheduler, Quality, Maintenance, and Coordinator agents. Reports include the exact Python-calculated data sent to the model.
- One-time API key display, owner-scoped key listing, and revocation.
- Public line status API with per-key rate limits and daily API quotas.
- Usage and Free/Pro entitlement dashboard.
- Responsive dashboard at `/` for authentication and operations.

## Local setup â€” Windows PowerShell

From the project folder:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

If PowerShell blocks virtual environment activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in that terminal and activate again. The guarded copy command preserves an existing private `.env`.

### Environment variables

Set these in the private `.env` locally or in the hosting provider's environment settings. `.env.example` contains placeholders only.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Supabase PostgreSQL connection URI |
| `SECRET_KEY` | Private JWT signing secret |
| `JWT_ALGORITHM` | JWT signing algorithm; normally `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | JWT lifetime in minutes |
| `GROQ_API_KEY` | Groq credential for AI recommendations |
| `GROQ_MODEL` | Configurable Groq chat model name |
| `PYTHON_VERSION` | Render runtime pin; configured as `3.11.9` in `render.yaml` |

Generate a JWT secret locally with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

In Supabase, copy the PostgreSQL connection URI from **Project Settings â†’ Database â†’ Connection string** into `.env`. Use the connection mode and SSL settings provided for the Supabase project. Never commit `.env` or paste its values into source files.

### Start the app

```powershell
uvicorn main:app --reload
```

Dashboard: <http://127.0.0.1:8000/>
Swagger: <http://127.0.0.1:8000/docs>
Health: <http://127.0.0.1:8000/health>

## Dashboard use

Create an account or sign in. The dashboard keeps the JWT in `sessionStorage` for the current browser tab and clears it at sign-out. This avoids long-lived local storage but does not protect a token from same-origin JavaScript if an XSS vulnerability is introduced; dynamic API content is therefore rendered with `textContent`.

Create a factory line with one or more stations, select it, and run simulation ticks. The Disruptions view can schedule `machine_breakdown`, `supply_delay`, or `quality_drop` events. The AI Agents view runs specialists or the full crew and displays report history. The API Keys section shows each new plaintext key once and never stores it in the browser. Usage and Plan displays current counters and limits; it does not sell or upgrade plans.

## API overview

Use `POST /auth/register`, then `POST /auth/login` with form fields `username` and `password`. Send the returned token as `Authorization: Bearer <token>`.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/auth/me` | Authenticated profile |
| POST / GET | `/lines` | Create/list factory lines |
| GET / PUT / DELETE | `/lines/{line_id}` | Retrieve/update/delete an owned line |
| POST / GET | `/lines/{line_id}/simulate/tick`, `/lines/{line_id}/status` | Run ticks and read status |
| POST / GET | `/lines/{line_id}/disruptions` | Inject/list disruptions |
| POST | `/lines/{line_id}/agents/scheduler` | Scheduling recommendation |
| POST | `/lines/{line_id}/agents/quality` | Quality recommendation |
| POST | `/lines/{line_id}/agents/maintenance` | Maintenance recommendation |
| POST | `/lines/{line_id}/agents/run-all` | Three specialists plus coordinator |
| GET | `/lines/{line_id}/agents/reports` | Tenant-scoped saved report history |
| POST / GET / DELETE | `/api-keys` and `/api-keys/{key_id}` | Create/list/revoke API keys |
| GET | `/api/v1/lines/{line_id}/status` | API-key authenticated public status |
| GET | `/usage` | Current plan and usage |

The public endpoint expects an `x-api-key: dts_â€¦` header and does not use JWT. It checks that the key owner owns the requested line.

## AI agents

- **Scheduler:** latest 10 simulation ticks, station totals, defects, and active disruptions.
- **Quality:** station defect rates and Python-calculated flags above 5%.
- **Maintenance:** lifetime station production with a configurable 5,000-unit wear proxy threshold.
- **Coordinator:** runs the three specialists and prioritizes their recommendations, including conflicts.

One `run-all` call counts as one daily agent run and saves four `AgentRun` records on success. Requests without production history return HTTP 400. Missing Groq configuration or provider failures return a service error without exposing provider details. Automated tests never make live Groq calls.

## Plans, usage, and rate limits

| Feature | Free | Pro |
|---|---:|---:|
| Factory lines | 1 | 999 |
| Agent runs per UTC day | 10 | 1,000 |
| Public API calls per UTC day | 200 | 50,000 |

The plan is an internal entitlement. No payment gateway or self-service upgrade is implemented. `GET /usage` reports line usage, daily counters, limits, and the UTC reset date. The 30-per-minute rate limit is separate from the daily API quota.

## Database safety and migrations

Set `DATABASE_URL` to the PostgreSQL connection string supplied by your database provider before starting the app. The application creates missing mapped tables at startup and then runs the additive, idempotent `migrate_phase2_schema` migration. This migration adds the nullable `api_keys.key_prefix` field when it is missing; newly created keys populate it, and older rows without it remain supported. Existing `usage_date`, `agent_runs`, and `api_calls` fields are reused for daily counters. Startup does not drop or recreate existing tables. Tests use isolated in-memory SQLite and never connect to Supabase.

## Render deployment preparation

The repository includes `render.yaml` for a free Python web service and `.python-version` to pin Python 3.11.9. To deploy:

1. Push this repository to a Git provider connected to Render.
2. In Render, create a **Blueprint** from the repository so it reads `render.yaml`.
3. Enter private values for `DATABASE_URL`, `SECRET_KEY`, and `GROQ_API_KEY`; set `GROQ_MODEL` to an available model. The Blueprint also configures the JWT settings and Python version.
4. Deploy and check the service's `/health`, `/docs`, and `/` URLs.

Render build command: `pip install -r requirements.txt`
Render start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`

Deployment has **not** been performed from this workspace. Render's free web services spin down after 15 minutes without inbound traffic and typically take about a minute to start again on the next request ([Render free instance behavior](https://render.com/docs/free)). The service filesystem is ephemeral, so Supabase remains the persistent data store.

## Known limitations

- The SlowAPI default memory store is per process. Multiple workers or instances need shared rate-limit storage to enforce a single global per-key limit.
- There is no billing integration; Pro entitlements must be set through an approved administrative/billing path.
- Groq recommendations require valid provider credentials and network access.
- `/health` is the existing process health response and does not test database connectivity.
- Browser automation is not installed in this project; frontend verification uses the served assets, API tests, and JavaScript syntax checks where Node.js is available.

## Tests

```powershell
python -m compileall -q .
python -m pytest -q
```
