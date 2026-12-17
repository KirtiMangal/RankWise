from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    app_name: str = "RankWise"
    api_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./rankwise.db"
    jwt_secret: str = "rankwise-dev-only-secret-change-before-production-32bytes"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    storage_dir: Path = Path("./storage")
    max_resume_bytes: int = 5 * 1024 * 1024  # 5 MiB
    signed_url_ttl_seconds: int = 300

    ai_enabled: bool = False
    ai_provider: str = "heuristic"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
