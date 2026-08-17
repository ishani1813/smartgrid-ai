"""
LLM copilot endpoint (Google Gemini, free tier).

This is the "energy analyst copilot" node in the architecture diagram: it
sits downstream of the decision engine and answers natural-language
questions by grounding the LLM's context window in live data pulled
straight from Postgres (region totals, active alerts, current forecast) --
a lightweight form of retrieval-augmented generation. The model is
instructed never to state numbers that aren't in that grounding payload.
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
        with open(_PROMPT_PATH) as f:
            return f.read()
    except FileNotFoundError:
        return (
            "You are an energy grid analyst copilot. Answer only using the "
            "JSON data snapshot provided, and say so if it's insufficient."
        )


def _build_grounding(region: str | None) -> dict:
    target_region = region or "central"
    forecaster = get_forecaster(target_region)
    predicted_mw, status = forecaster.predict([])
    forecast_points = build_forecast_points(predicted_mw)[:6]

    alerts = fetch_all(
        """
        SELECT meter_id, region, severity, z_score, message, ts
        FROM alerts
        ORDER BY ts DESC
        LIMIT 10
        """
    )

    return {
        "region_totals": region_summary(),
        "active_alerts": alerts,
        "forecast": {
            "region": target_region,
            "model_status": status,
            "next_6_hours_mw": [
                {"forecast_ts": str(p["forecast_ts"]), "predicted_mw": p["predicted_mw"]}
                for p in forecast_points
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
                "environment to enable the LLM analyst. Get a free key at "
                "https://aistudio.google.com/apikey. The grounding data it "
                "would have used is available via /api/readings/summary, "
                "/api/alerts, and /api/forecast."
            ),
        )

    import google.generativeai as genai

    genai.configure(api_key=settings.gemini_api_key)
    system_prompt = _load_system_prompt()

    model = genai.GenerativeModel(
        model_name="gemini-flash-latest",
        system_instruction=system_prompt,
    )

    try:
        response = model.generate_content(
            f"Data snapshot:\n{grounding}\n\nAnalyst question: {request.question}"
        )
        answer = response.text
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=502,
            detail=f"Gemini API error: {exc}",
        )

    return CopilotResponse(answer=answer, grounded_in=grounding)
