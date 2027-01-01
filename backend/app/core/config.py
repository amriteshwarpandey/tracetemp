"""Settings shared by every process (API, worker, scheduler, CLI)."""

from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "dev-only-secret-change-me-0123456789abcdef"


class CoreSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    # SQLite keeps `uvicorn app.main:app` a zero-dependency start. Docker and CI use PostgreSQL.
    database_url: str = "sqlite:///./dev.db"
    redis_url: str | None = None
    # thread: background thread in the API process, for local development
    # celery: real workers, needs REDIS_URL
    # eager:  run in the caller, for tests
    task_mode: Literal["thread", "celery", "eager"] = "thread"

    secret_key: str = DEV_SECRET
    access_token_minutes: int = 12 * 60
    allowed_origins: list[str] = ["http://localhost:3000"]
    login_attempts_per_minute: int = 10
    log_level: str = "INFO"

    @model_validator(mode="after")
    def _refuse_unsafe_production(self):
        if self.environment == "production" and (self.secret_key == DEV_SECRET or len(self.secret_key) < 32):
            raise ValueError("SECRET_KEY must be set to at least 32 random characters in production")
        if self.task_mode == "celery" and not self.redis_url:
            raise ValueError("TASK_MODE=celery needs REDIS_URL")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"
