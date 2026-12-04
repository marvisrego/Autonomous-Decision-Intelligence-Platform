import os
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", ".env.local"),
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )
    app_env: Literal["development", "test", "production"] = Field(
        default_factory=lambda: "production" if os.environ.get("VERCEL") == "1" else "development"
    )
    execution_backend: Literal["local", "vercel_workflow"] = Field(
        default_factory=lambda: "vercel_workflow" if os.environ.get("VERCEL") == "1" else "local"
    )
    artifact_backend: Literal["local", "postgres"] = Field(
        default_factory=lambda: "postgres" if os.environ.get("VERCEL") == "1" else "local"
    )
    execution_mode: Literal["mock", "real_provider"] = "mock"
    database_profile: Literal["local", "cloud"] = "local"
    business_database_readonly_url: SecretStr = SecretStr("")
    application_database_url: SecretStr = SecretStr("")
    checkpoint_database_url: SecretStr = SecretStr("")
    nvidia_api_key: SecretStr = SecretStr("")
    nvidia_chat_url: str = ""
    nvidia_embedding_url: str = ""
    nvidia_reranking_url: str = Field(
        default="", validation_alias=AliasChoices("nvidia_reranking_url", "reranking_url")
    )
    # Legacy chat base URL; explicit NVIDIA_CHAT_URL takes precedence.
    nvidia_base_url: str = ""
    classifier_model: str = ""
    planner_model: str = ""
    sql_model: str = ""
    worker_model: str = ""
    judge_model: str = ""
    qdrant_url: str = ""
    qdrant_api_key: SecretStr = SecretStr("")
    qdrant_collection: str = ""
    embedding_model: str = ""
    reranking_model: str = ""
    supabase_url: str = ""
    supabase_publishable_key: str = ""
    supabase_jwt_audience: str = "authenticated"
    allowed_origins: str = "http://localhost:5173"
    artifact_root: Path = Field(
        default_factory=lambda: (
            Path(tempfile.gettempdir()) / "aegis-compute"
            if os.environ.get("VERCEL") == "1"
            else Path("artifacts")
        )
    )
    max_active_runs: int = Field(default=1, ge=1, le=4)
    max_query_rows: int = Field(default=10000, ge=1, le=10000)
    query_timeout_ms: int = Field(default=10000, ge=100, le=15000)
    max_provider_rpm: int = Field(default=30, ge=1, le=40)
    max_provider_calls_per_run: int = Field(default=20, ge=1, le=40)
    # Retained for historical usage accounting; OpenRouter fallback is disabled.
    max_openrouter_daily_calls: int = Field(default=0, ge=0, le=0)
    provider_timeout_seconds: float = Field(default=60, ge=1, le=90)
    fault_injection_enabled: bool = False
    public_guest_runs_enabled: bool = False

    @property
    def guest_runs_available(self) -> bool:
        return (
            self.public_guest_runs_enabled
            and self.app_env == "production"
            and self.execution_backend == "vercel_workflow"
            and self.execution_mode == "real_provider"
        )

    @classmethod
    def from_profile(cls, profile: str, **overrides) -> "Settings":
        if profile not in {"local", "cloud"}:
            raise ValueError("INVALID_DATABASE_PROFILE")
        return cls(
            **{"_env_file": (".env", ".env." + profile), "database_profile": profile, **overrides}
        )

    @model_validator(mode="after")
    def validate_mode(self) -> "Settings":
        if self.execution_backend == "vercel_workflow" and self.artifact_root == Path("artifacts"):
            self.artifact_root = Path(tempfile.gettempdir()) / "aegis-compute"
        if os.environ.get("VERCEL") == "1" and (
            self.app_env != "production"
            or self.database_profile != "cloud"
            or self.execution_backend != "vercel_workflow"
            or self.artifact_backend != "postgres"
        ):
            raise ValueError(
                "Vercel requires production auth, cloud data, durable workflows and PostgreSQL artifacts"
            )
        if self.execution_backend == "vercel_workflow" and self.provider_timeout_seconds > 60:
            raise ValueError(
                "Hosted workflow calls must use a provider deadline at most 60 seconds"
            )
        if self.execution_mode == "real_provider":
            required = (
                self.nvidia_api_key.get_secret_value(),
                self.chat_url,
                self.classifier_model,
                self.planner_model,
                self.sql_model,
                self.worker_model,
                self.judge_model,
            )
            if not all(required):
                raise ValueError(
                    "Real provider mode requires NVIDIA configuration and all role models"
                )
        if self.app_env == "production" and not self.supabase_url:
            raise ValueError("Production requires Supabase authentication configuration")
        return self

    @property
    def chat_url(self) -> str:
        if self.nvidia_chat_url:
            return self.nvidia_chat_url
        if self.nvidia_base_url:
            return self.nvidia_base_url.rstrip("/") + "/chat/completions"
        return ""

    @property
    def origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    default_profile = "cloud" if os.environ.get("VERCEL") == "1" else "local"
    return Settings.from_profile(os.environ.get("AEGIS_RUNTIME_PROFILE", default_profile))
