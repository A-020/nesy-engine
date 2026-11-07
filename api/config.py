"""Task 4.1: application settings.

All settings come from environment variables or the `.env` file in the
project root. Nothing secret is written in the code.

    from api.config import get_settings
    settings = get_settings()

Written for Python 3.9 (the Experta venv), so no `X | None` syntax.
"""
from functools import lru_cache
from typing import List, Literal

from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_JWT_SECRET = "change-me-in-env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8",
                                      extra="ignore", case_sensitive=False)

    # ---- App ----
    app_name: str = "NeSy Security Assistant"
    environment: Literal["development", "production", "test"] = "development"
    api_prefix: str = "/api"

    # "neo4j" builds the real NeSyService (Phase 2 + 3).
    # "mock" uses a fake service, so the API runs without Neo4j or a model.
    service_backend: Literal["neo4j", "mock"] = "neo4j"

    # ---- Frontend (CORS) ----
    # Vite dev server runs on 5173. Comma-separated in .env.
    # Kept as a plain string: pydantic-settings tries to read list fields from
    # .env as JSON, which fails on "a,b". Use `cors_origin_list` in code.
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # ---- Database (Task 4.2) ----
    database_url: str = "sqlite:///./data/nesy_app.db"

    # ---- Authentication (Task 4.3) ----
    # SecretStr prints as '**********' in errors, logs and repr().
    # Read the real value with .get_secret_value().
    jwt_secret: SecretStr = Field(default=SecretStr(DEFAULT_JWT_SECRET), min_length=16)
    jwt_expire_minutes: int = 60 * 24 * 7          # one week
    cookie_secure: bool = False                     # True when served over HTTPS

    # ---- External services (health checks) ----
    neo4j_uri: str = "bolt://127.0.0.1:7687"   # not localhost: IPv6 first on Windows (Task 4.19b)
    neo4j_user: str = "neo4j"
    neo4j_password: SecretStr = SecretStr("")
    neo4j_database: str = "neurosymbolic-db"
    # Shared with the Phase 3 language layer (language/config.py), so one
    # .env line controls both. 127.0.0.1 avoids a 2 s IPv6 delay on Windows.
    ollama_url: str = Field(default="http://127.0.0.1:11434",
                            validation_alias=AliasChoices("OLLAMA_HOST", "OLLAMA_URL", "ollama_url"))
    gemini_api_key: SecretStr = SecretStr("")
    gemini_daily_limit: int = Field(default=20,
                                    validation_alias=AliasChoices("LLM_RPD", "gemini_daily_limit"))

    # ---- Models evaluated in Phase 3 (Task 4.19d) ----
    # Comma-separated model names. The menu shows these by default; other models stay
    # available behind a setting and are labelled "not evaluated". The Phase 3 results were
    # measured with qwen3:4b (SLM) and gemini-3.5-flash-lite (LLM) (user, 2026-11-08).
    evaluated_models: str = "qwen3:4b,gemini-3.5-flash-lite"

    # ---- Limits ----
    max_message_chars: int = 2000
    # Task 4.20: the largest request body accepted (a message is at most 2000 characters).
    max_body_bytes: int = 64 * 1024

    # ---- Hosts (Task 4.20) ----
    # Host header values the server answers to (Starlette TrustedHostMiddleware). Comma-separated.
    # "testserver" is the FastAPI test client. In production, set the real domain name.
    allowed_hosts: str = "localhost,127.0.0.1,::1,testserver"
    # Phone testing on the home or campus network (2026-11-08): in development, also accept a Host
    # that is a private network address of this PC (10.x, 172.16-31.x, 192.168.x), which changes
    # from day to day. Never in production. ALLOW_LAN=false turns it off.
    allow_lan: bool = True

    def evaluated(self) -> set:
        return {m.strip() for m in self.evaluated_models.split(",") if m.strip()}

    @model_validator(mode="after")
    def _safe_in_production(self):
        """Anyone who knows the default secret could forge a login token."""
        if (self.environment == "production"
                and self.jwt_secret.get_secret_value() == DEFAULT_JWT_SECRET):
            raise ValueError("Set JWT_SECRET in .env before running in production")
        if self.environment == "production" and not self.cookie_secure:
            # Task 4.20: over plain HTTP the session cookie could be read on the network.
            raise ValueError("Set COOKIE_SECURE=true in production (the site must use HTTPS)")
        if self.environment == "production" and "*" in self.allowed_host_list:
            raise ValueError("Set ALLOWED_HOSTS to the real domain name in production, not *")
        return self

    @property
    def lan_hosts_allowed(self) -> bool:
        return self.allow_lan and self.environment == "development"

    @property
    def allowed_host_list(self) -> List[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    """One Settings object for the whole app. Tests clear the cache to override."""
    return Settings()
