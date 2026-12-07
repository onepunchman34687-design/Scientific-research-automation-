"""Application configuration loaded from environment variables."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Aperture Scientific Research Platform"
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'research.db').as_posix()}"
    storage_dir: Path = BACKEND_DIR / "storage"

    secret_key: str = "insecure-development-key-change-me"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7

    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    max_upload_bytes: int = 15 * 1024 * 1024
    allowed_upload_formats: str = "csv,xlsx,json"

    # LLM provider (OpenAI-compatible, Groq by default). Optional: agents fall
    # back to deterministic rule-based reasoning when no key is configured.
    llm_provider: str = "groq"
    groq_api_key: str | None = None
    groq_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = "llama-3.3-70b-versatile"
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 2

    # Literature APIs
    literature_timeout_seconds: float = 20.0
    literature_max_results: int = 6
    openalex_mailto: str | None = None

    max_revision_cycles: int = 3
    require_human_approval: bool = True
    rate_limit_per_minute: int = 120
    disable_rate_limit: bool = False

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def upload_formats(self) -> set[str]:
        return {f.strip().lower() for f in self.allowed_upload_formats.split(",") if f.strip()}


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    (BACKEND_DIR / "data").mkdir(parents=True, exist_ok=True)
    return settings
