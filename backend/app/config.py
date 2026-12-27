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
    cors_origins: str = os.getenv("CORS_ORIGINS", "http://localhost:5173")

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()
