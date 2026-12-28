"""AgentGuard runtime configuration."""

from __future__ import annotations

import secrets

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGENTGUARD_", env_file=".env")

    env: str = "development"

    # Database
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "agentguard"
    postgres_user: str = "agentguard"
    postgres_password: str = "changeme"

    # OPA
    opa_url: str = "http://localhost:8181"
    opa_timeout_seconds: float = 2.0

    # Audit
    audit_db: str = "sqlite+aiosqlite:///agentguard_audit.db"

    # JWT authentication — override AGENTGUARD_JWT_SIGNING_KEY in production
    jwt_signing_key: str = Field(default_factory=lambda: secrets.token_hex(32))
    jwt_algorithm: str = "HS256"
    jwt_default_ttl_minutes: int = 60

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


settings = Settings()
