"""Configuration, read only from environment variables (never hardcoded secrets)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

VALID_ENVS = ("development", "test", "staging", "production", "restore-test")


def normalize_db_url(url: str) -> str:
    """Railway hands out postgres:// or postgresql:// URLs; SQLAlchemy needs the psycopg driver."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def _bool(value: str | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Settings:
    app_env: str
    database_url: str
    secret_key: str
    storage_dir: str
    force_https: bool = True
    idle_minutes: int = 60
    trusted_proxy_count: int = 1
    public_base_url: str | None = None
    max_upload_mb: int = 50
    extra: dict = field(default_factory=dict)

    @classmethod
    def from_env(cls, env: dict | None = None) -> "Settings":
        env = dict(os.environ if env is None else env)
        missing = [k for k in ("APP_ENV", "DATABASE_URL", "SECRET_KEY", "STORAGE_DIR") if not env.get(k)]
        if missing:
            raise RuntimeError("Missing required environment variables: " + ", ".join(missing))
        app_env = env["APP_ENV"]
        if app_env not in VALID_ENVS:
            raise RuntimeError(f"APP_ENV must be one of {VALID_ENVS}")
        if len(env["SECRET_KEY"]) < 32:
            raise RuntimeError("SECRET_KEY must be at least 32 characters")
        return cls(
            app_env=app_env,
            database_url=normalize_db_url(env["DATABASE_URL"]),
            secret_key=env["SECRET_KEY"],
            storage_dir=env["STORAGE_DIR"],
            # HTTPS is enforced everywhere except local development / unit tests unless overridden.
            force_https=_bool(env.get("FORCE_HTTPS"), app_env not in ("development", "test")),
            idle_minutes=int(env.get("SESSION_IDLE_MINUTES", "60")),
            trusted_proxy_count=int(env.get("TRUSTED_PROXY_COUNT", "1")),
            public_base_url=env.get("PUBLIC_BASE_URL") or None,
            max_upload_mb=int(env.get("MAX_UPLOAD_MB", "50")),
        )
