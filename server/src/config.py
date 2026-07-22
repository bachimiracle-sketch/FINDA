"""Environment-driven settings. Required secrets have no default — a missing
one raises at import time instead of silently falling back (the exact bug
class that shipped `Admin@1234!` and `change-me-in-production-*` in v1).
"""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Required — no defaults. Missing any of these fails startup.
    database_url: str = Field(...)

    # Required — explicit allowlist, never a wildcard (v1's CORS misconfig).
    cors_allowed_origins: list[str] = Field(...)

    environment: str = "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
