import logging
import time

import psycopg2
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator

from app.config import settings
from app.database import get_connection
from app.routers import alerts, copilot, forecast, readings
from app.schema import ensure_schema

logger = logging.getLogger(__name__)

app = FastAPI(
    title="SmartGrid AI API",
    description="Real-time energy demand & grid optimization platform",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(readings.router)
app.include_router(forecast.router)
app.include_router(alerts.router)
app.include_router(copilot.router)

# Prometheus metrics are exposed on the internal /metrics endpoint. Health
# endpoints and the metrics endpoint itself are excluded to avoid noise.
Instrumentator(excluded_handlers=[r"/metrics", r"/api/health.*"]).instrument(app).expose(
    app, endpoint="/metrics", include_in_schema=False
)


@app.on_event("startup")
def on_startup():
    # Retry transient database startup failures instead of failing immediately.
    for attempt in range(10):
        try:
            ensure_schema()
            break
        except psycopg2.OperationalError:
            if attempt == 9:
                logger.exception("Database unavailable after startup retries")
                raise
            delay = min(2 ** attempt, 15)
            logger.warning("Database unavailable; retrying in %s seconds", delay)
            time.sleep(delay)

    if settings.demo_mode:
        from app.demo_seed import start_demo_seed
        start_demo_seed()


@app.get("/api/health/live")
def liveness():
    """Process health only; deliberately independent of external services."""
    return {"status": "alive", "service": "smartgrid-ai-backend"}


@app.get("/api/health/ready")
def readiness():
    """Ready only when the database dependency accepts a simple query."""
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
    except psycopg2.Error as exc:
        logger.warning("Readiness check failed: database unavailable: %s", exc)
        raise HTTPException(status_code=503, detail="database unavailable") from exc
    return {"status": "ready", "service": "smartgrid-ai-backend"}


@app.get("/api/health")
def health():
    # Preserve the original response contract for existing clients and tests.
    return {"status": "ok", "service": "smartgrid-ai-backend"}
