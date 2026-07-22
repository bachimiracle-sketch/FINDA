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
    jwt_secret_key: str = Field(...)
    provisioning_signing_key: str = Field(...)
    admin_password: str = Field(...)

    # Required — explicit allowlist, never a wildcard (v1's CORS misconfig).
    cors_allowed_origins: list[str] = Field(...)

    admin_username: str = "admin"
    environment: str = "development"

    jwt_access_token_ttl_minutes: int = 15
    jwt_refresh_token_ttl_days: int = 7

    # Two-tier agent cadence, per ARCHITECTURE.md §6.
    agent_heartbeat_interval_seconds: int = 600
    agent_full_scan_interval_seconds: int = 3600
    agent_offline_after_missed_heartbeats: int = 2
    agent_offline_suspected_after_missed_heartbeats: int = 6

    # Retention policy, per ARCHITECTURE.md §11.
    routine_result_retention_days: int = 7


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
