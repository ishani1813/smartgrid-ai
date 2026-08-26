import os
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = os.getenv(
        "DATABASE_URL", "postgresql://smartgrid:smartgrid@localhost:5432/smartgrid"
    )
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    model_artifacts_dir: str = os.getenv("MODEL_ARTIFACTS_DIR", "/app/model_artifacts")
    default_region: str = "central"
    demo_mode: bool = os.getenv("DEMO_MODE", "false").lower() == "true"


settings = Settings()
