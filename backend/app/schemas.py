from datetime import datetime

from pydantic import BaseModel


class ReadingOut(BaseModel):
    meter_id: str
    region: str
    ts: datetime
    consumption_kwh: float
    voltage: float
    is_anomaly: bool


class AlertOut(BaseModel):
    meter_id: str
    region: str
    ts: datetime
    consumption_kwh: float
    z_score: float
    severity: str
    message: str


class ForecastPoint(BaseModel):
    forecast_ts: datetime
    predicted_mw: float


class ForecastResponse(BaseModel):
    region: str
    generated_at: datetime
    horizon_hours: int
    points: list[ForecastPoint]
    model_status: str  # "trained" | "fallback"


class CopilotRequest(BaseModel):
    question: str
    region: str | None = None


class CopilotResponse(BaseModel):
    answer: str
    grounded_in: dict
