"""
LLM copilot endpoint grounded in current PostgreSQL readings, alerts and forecasts.
"""
import os

from fastapi import APIRouter, HTTPException

from app.database import fetch_all
from app.ml.forecaster import build_forecast_points, get_forecaster
from app.routers.readings import region_summary
from app.schemas import CopilotRequest, CopilotResponse

router = APIRouter(prefix="/api/copilot", tags=["copilot"])

_PROMPT_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "..", "llm", "prompts", "copilot_system_prompt.txt"
)


def _load_system_prompt() -> str:
    try:
        with open(_PROMPT_PATH, encoding="utf-8") as prompt_file:
            return prompt_file.read()
    except OSError:
        return (
            "You are an energy grid analyst copilot. Use only the supplied JSON "
            "snapshot. Do not invent measurements, alerts, forecasts, or trends. "
            "If the snapshot lacks evidence, say so explicitly."
        )


def _recent_hourly_load_mw(region: str, hours: int = 168) -> list[float]:
    rows = fetch_all(
        """
        SELECT date_trunc('hour', ts) AS hour,
               SUM(consumption_kwh) / 1000.0 AS load_mw
        FROM meter_readings
        WHERE region = %s
          AND ts >= now() - (%s || ' hours')::interval
        GROUP BY hour
        ORDER BY hour ASC
        """,
        (region, hours),
    )
    return [float(row["load_mw"]) for row in rows]


def _build_grounding(region: str | None) -> dict:
    target_region = region or "central"
    forecaster = get_forecaster(target_region)
    recent_load = _recent_hourly_load_mw(target_region)
    predicted_mw, status = forecaster.predict(recent_load)
    forecast_points = build_forecast_points(predicted_mw)[:6]

    alerts = fetch_all(
        """
        SELECT meter_id, region, severity, z_score, message, ts
        FROM alerts
        WHERE region = %s
        ORDER BY ts DESC
        LIMIT 10
        """,
        (target_region,),
    )

    summaries = region_summary()
    selected_summary = [
        item for item in summaries if item["region"] == target_region
    ]
    return {
        "region": target_region,
        "region_totals": selected_summary,
        "active_alerts": alerts,
        "forecast": {
            "region": target_region,
            "model_status": status,
            "history_hours_available": len(recent_load),
            "next_6_hours_mw": [
                {"forecast_ts": str(point["forecast_ts"]), "predicted_mw": point["predicted_mw"]}
                for point in forecast_points
            ],
        },
    }


@router.post("/chat", response_model=CopilotResponse)
def chat(request: CopilotRequest):
    from app.config import settings

    grounding = _build_grounding(request.region)

    if not settings.gemini_api_key:
        raise HTTPException(
            status_code=503,
            detail=(
                "Copilot is not configured: set GEMINI_API_KEY in the backend "
                "environment to enable the LLM analyst. For raw measured data without "
                "the LLM, use /api/readings/summary; additional grounding data "
                "is available through the readings, alerts, and forecast APIs."
            ),
        )

    import google.generativeai as genai

    genai.configure(api_key=settings.gemini_api_key)
    model = genai.GenerativeModel(
        model_name="gemini-flash-latest",
        system_instruction=_load_system_prompt(),
    )

    try:
        response = model.generate_content(
            "Use only the following database snapshot to answer the analyst's "
            "question. Distinguish measured data from model forecasts, identify "
            "the forecast model status, and state when information is missing. "
            "Never infer facts for another region.\n\n"
            f"Database snapshot (JSON):\n{grounding}\n\n"
            f"Analyst question: {request.question}"
        )
        answer = response.text
        if not answer:
            raise ValueError("Gemini returned an empty response")
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail="Gemini API request failed") from exc

    return CopilotResponse(answer=answer, grounded_in=grounding)
