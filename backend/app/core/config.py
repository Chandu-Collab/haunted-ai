"""Application settings, loaded from environment variables (and `.env` in development)."""

from functools import lru_cache

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = "development"

    # Database. Accepts the same `postgresql://...` URL the Node server uses.
    database_url: str = "sqlite+aiosqlite:///./haunted.db"

    # Auth. No default: the app refuses to start without a real secret.
    # Use the same value as the Node server so existing login tokens keep working.
    jwt_secret: str = Field(min_length=32)
    jwt_expires_days: int = 30

    # AI
    gemini_api_key: str = Field(
        default="", validation_alias=AliasChoices("GEMINI_API_KEY", "GEMINI_KEY", "GOOGLE_API_KEY")
    )
    gemini_model: str = "gemini-flash-latest"
    gemini_embedding_model: str = "gemini-embedding-001"
    ai_timeout_seconds: float = 30.0

    # Optional: OpenWeather key for real weather. Without it, simulated weather is used.
    weather_api_key: str = ""

    # CORS: comma-separated list of allowed frontend origins.
    cors_origins: str = (
        "https://haunted-ai.netlify.app,http://localhost:5173,http://localhost:5174,"
        "http://127.0.0.1:5173"
    )

    # Uploads
    upload_dir: str = "uploads"
    max_upload_bytes: int = 5 * 1024 * 1024
    max_image_base64_chars: int = 8 * 1024 * 1024

    # Rate limits (requests per minute per client IP)
    rate_limit_chat_per_minute: int = 30
    rate_limit_auth_per_minute: int = 10
    rate_limit_ai_per_minute: int = 30

    @field_validator("database_url")
    @classmethod
    def use_async_driver(cls, value: str) -> str:
        """Turn a plain Postgres URL (as used by Node/Prisma) into an asyncpg URL."""
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+asyncpg://" + value[len(prefix) :]
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
