"""Application settings loaded from environment variables.

Uses pydantic-settings for validation and type coercion.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration for the Presentation AI Analyzer.

    All fields can be overridden via environment variables or a .env file.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/discurso_app"

    # Redis / Celery broker
    REDIS_URL: str = "redis://localhost:6379/0"

    # Object storage (S3-compatible, e.g. MinIO)
    S3_BUCKET: str = "media"
    S3_ENDPOINT: str = "http://localhost:9000"
    S3_ACCESS_KEY: str = "minioadmin"
    S3_SECRET_KEY: str = "minioadmin"

    # JWT / Auth
    SECRET_KEY: str = "change-me-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # OpenAI
    OPENAI_API_KEY: str = ""

    # E-mail
    EMAIL_FROM: str = "noreply@example.com"
    EMAIL_HOST: str = "localhost"
    EMAIL_PORT: int = 587


# Module-level singleton — import this everywhere
settings = Settings()
