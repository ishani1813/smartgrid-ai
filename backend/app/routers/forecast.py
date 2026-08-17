from datetime import datetime, timezone

from fastapi import APIRouter

from app.database import fetch_all
from app.ml.forecaster import build_forecast_points, get_forecaster
from app.schemas import ForecastResponse

router = APIRouter(prefix="/api/forecast", tags=["forecast"])


def _recent_hourly_load_mw(region: str, hours: int = 168) -> list[float]:
    """
    Aggregates raw meter readings into an hourly regional load series (MW)
    for the forecaster's lookback window. Falls back to an empty list (the
    forecaster then uses its naive baseline) if there isn't enough history
    yet -- e.g. right after `docker compose up` before meters have streamed
    a full week of data.
    """
    rows = fetch_all(
        """
        SELECT date_trunc('hour', ts) AS hour, SUM(consumption_kwh) / 1000.0 AS load_mw
        FROM meter_readings
        WHERE region = %s AND ts >= now() - (%s || ' hours')::interval
        GROUP BY hour
        ORDER BY hour ASC
        """,
        (region, hours),
    )
    return [float(r["load_mw"]) for r in rows]


@router.get("", response_model=ForecastResponse)
def get_forecast(region: str = "central"):
    forecaster = get_forecaster(region)
    recent_load = _recent_hourly_load_mw(region)
    predicted_mw, status = forecaster.predict(recent_load)
    points = build_forecast_points(predicted_mw)

    return ForecastResponse(
        region=region,
        generated_at=datetime.now(timezone.utc),
        horizon_hours=len(points),
        points=points,
        model_status=status,
    )
