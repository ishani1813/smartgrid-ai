from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import alerts, copilot, forecast, readings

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


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "smartgrid-ai-backend"}
