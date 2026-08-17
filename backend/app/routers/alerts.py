from fastapi import APIRouter, Query

from app.database import fetch_all
from app.schemas import AlertOut

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


@router.get("", response_model=list[AlertOut])
def recent_alerts(limit: int = Query(50, le=500), severity: str | None = None):
    if severity:
        rows = fetch_all(
            """
            SELECT meter_id, region, ts, consumption_kwh, z_score, severity, message
            FROM alerts
            WHERE severity = %s
            ORDER BY ts DESC
            LIMIT %s
            """,
            (severity, limit),
        )
    else:
        rows = fetch_all(
            """
            SELECT meter_id, region, ts, consumption_kwh, z_score, severity, message
            FROM alerts
            ORDER BY ts DESC
            LIMIT %s
            """,
            (limit,),
        )
    return rows
