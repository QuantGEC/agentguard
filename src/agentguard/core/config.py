"""AgentGuard runtime configuration.

All settings are read from environment variables prefixed ``AGENTGUARD_``
(e.g. ``AGENTGUARD_JWT_SIGNING_KEY``).  A ``.env`` file in the project
root is loaded automatically when present.

Production startup validation
------------------------------
When ``AGENTGUARD_ENV=production`` the validator refuses to start if the
JWT signing key looks like a default or test value, preventing accidental
deployment with a weak secret.

Generate a production signing key::

    python -c "import secrets; print(secrets.token_hex(32))"
"""

from __future__ import annotations

import secrets

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

#: Weak key patterns that are explicitly rejected in production mode.
_WEAK_KEY_PATTERNS: tuple[str, ...] = (
    "changeme",
    "secret",
    "test",
    "dev",
    "default",
    "example",
    "password",
    "insecure",
)


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables.

    Attributes:
        env: Deployment environment — ``"development"``, ``"staging"``,
            or ``"production"``.  Controls startup validation strictness.
        postgres_host: PostgreSQL hostname.
        postgres_port: PostgreSQL port (default 5432).
        postgres_db: Database name.
        postgres_user: Database username.
        postgres_password: Database password.
        opa_url: Base URL of the OPA server sidecar.
        opa_timeout_seconds: Per-request OPA timeout before fail-closed.
        audit_db: SQLAlchemy async connection string for the audit event
            store (SQLite in development, PostgreSQL in production).
            Set ``AGENTGUARD_AUDIT_DB=postgresql+asyncpg://...`` in production.
        alert_webhook_url: Optional HTTP endpoint that receives a POST for
            every OPA DENY event.  Unset by default; set
            ``AGENTGUARD_ALERT_WEBHOOK_URL`` to enable fan-out to PagerDuty,
            Slack, or a SIEM ingest endpoint.
        jwt_signing_key: HS256 signing key for agent JWTs.  Set via
            ``AGENTGUARD_JWT_SIGNING_KEY`` in production.
        jwt_algorithm: JWT signing algorithm (default ``"HS256"``).
        jwt_default_ttl_minutes: Default token lifetime in minutes.
    """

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

    # Audit event store — SQLAlchemy async DSN; SQLite for dev, PostgreSQL for prod
    audit_db: str = "sqlite+aiosqlite:///agentguard_audit.db"

    # Alerting — fan-out DENY events to an HTTP webhook (PagerDuty / Slack / SIEM)
    alert_webhook_url: str | None = None

    # JWT authentication — override AGENTGUARD_JWT_SIGNING_KEY in production
    jwt_signing_key: str = Field(default_factory=lambda: secrets.token_hex(32))
    jwt_algorithm: str = "HS256"
    jwt_default_ttl_minutes: int = 60

    @property
    def database_url(self) -> str:
        """Async SQLAlchemy connection URL for PostgreSQL (asyncpg driver)."""
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def checkpoint_dsn(self) -> str:
        """psycopg3-compatible DSN for LangGraph ``AsyncPostgresSaver``.

        Uses the native ``postgresql://`` scheme (not SQLAlchemy's
        ``postgresql+asyncpg://``) as required by the psycopg3 driver.
        """
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @model_validator(mode="after")
    def validate_production_secrets(self) -> Settings:
        """Refuse to start in production with a weak or default JWT signing key.

        Raises:
            ValueError: When ``env == "production"`` and the signing key is
                shorter than 32 characters or matches a known weak pattern.
        """
        if self.env != "production":
            return self

        key = self.jwt_signing_key

        if len(key) < 32:
            raise ValueError(
                "AGENTGUARD_JWT_SIGNING_KEY must be at least 32 characters in production. "
                "Generate a secure key with: "
                "python -c \"import secrets; print(secrets.token_hex(32))\""
            )

        if any(pattern in key.lower() for pattern in _WEAK_KEY_PATTERNS):
            raise ValueError(
                "AGENTGUARD_JWT_SIGNING_KEY appears to be a default or test value. "
                "Set a cryptographically random key for production: "
                "AGENTGUARD_JWT_SIGNING_KEY=$(python -c \"import secrets; print(secrets.token_hex(32))\")"
            )

        return self


settings = Settings()
