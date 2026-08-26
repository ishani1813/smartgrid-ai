from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import alerts, copilot, forecast, readings
from app.schema import ensure_schema

app = FastAPI(
    title="SmartGrid AI API",
    description="Real-time energy demand & grid optimization platform",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten to the dashboard's origin in production
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(readings.router)
app.include_router(forecast.router)
app.include_router(alerts.router)
app.include_router(copilot.router)


@app.on_event("startup")
def on_startup():
    ensure_schema()
    if settings.demo_mode:
        from app.demo_seed import start_demo_seed
        start_demo_seed()


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "smartgrid-ai-backend"}
