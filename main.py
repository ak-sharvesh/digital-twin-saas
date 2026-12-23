"""FastAPI application entry point."""
import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from fastapi.staticfiles import StaticFiles

from database import DATABASE_URL, create_tables
from limiter import limiter
from routes_agents import router as agents_router
from routes_auth import router as auth_router
from routes_disruptions import router as disruptions_router
from routes_keys import router as keys_router
from routes_lines import router as lines_router
from routes_public import router as public_router
from routes_simulation import router as simulation_router
from routes_usage import router as usage_router

load_dotenv()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Allows the API process and Swagger to start before credentials are configured.
    # Database-backed requests require DATABASE_URL and provision tables on startup.
    configured_url = os.getenv("DATABASE_URL") or DATABASE_URL
    if configured_url:
        # create_tables uses the configured SQLAlchemy engine and registers all
        # Phase 1 mappings before issuing additive CREATE TABLE IF NOT EXISTS.
        create_tables()
    yield


app = FastAPI(title="Industrial Digital Twin API", version="1.0.0", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.include_router(auth_router)
app.include_router(lines_router)
app.include_router(simulation_router)
app.include_router(disruptions_router)
app.include_router(agents_router)
app.include_router(keys_router)
app.include_router(public_router)
app.include_router(usage_router)

STATIC_DIR = Path(__file__).resolve().parent / "static"
if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def dashboard_root():
    if not STATIC_DIR.is_dir():
        raise HTTPException(status_code=404, detail="Dashboard assets are not installed")
    return RedirectResponse(url="/static/index.html", status_code=302)


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok"}
