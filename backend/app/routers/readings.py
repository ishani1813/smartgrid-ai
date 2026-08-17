from fastapi import APIRouter, Query

from app.database import fetch_all
from app.schemas import ReadingOut

router = APIRouter(prefix="/api/readings", tags=["readings"])


@router.get("/live", response_model=list[ReadingOut])
def live_readings(limit: int = Query(100, le=1000), region: str | None = None):
    if region:
        rows = fetch_all(
            """
            SELECT meter_id, region, ts, consumption_kwh, voltage, is_anomaly
            FROM meter_readings
            WHERE region = %s
            ORDER BY ts DESC
            LIMIT %s
            """,
            (region, limit),
        )
    else:
        rows = fetch_all(
            """
            SELECT meter_id, region, ts, consumption_kwh, voltage, is_anomaly
            FROM meter_readings
            ORDER BY ts DESC
            LIMIT %s
            """,
            (limit,),
        )
    return rows


@router.get("/summary")
def region_summary():
    """Current total load (kWh, last reading per meter) grouped by region."""
    rows = fetch_all(
        """
        SELECT DISTINCT ON (meter_id) meter_id, region, consumption_kwh, ts
        FROM meter_readings
        ORDER BY meter_id, ts DESC
        """
    )
    totals: dict[str, float] = {}
    for row in rows:
        totals[row["region"]] = totals.get(row["region"], 0.0) + row["consumption_kwh"]
    return [{"region": region, "total_kwh": round(total, 2)} for region, total in totals.items()]


@router.get("/timeseries")
def timeseries(minutes: int = Query(60, le=1440)):
    rows = fetch_all(
        """
        SELECT date_trunc('minute', ts) AS minute, SUM(consumption_kwh) AS total_kwh
        FROM meter_readings
        WHERE ts >= now() - (%s || ' minutes')::interval
        GROUP BY minute
        ORDER BY minute ASC
        """,
        (minutes,),
    )
    return [{"minute": str(r["minute"]), "total_kwh": round(float(r["total_kwh"]), 2)} for r in rows]
