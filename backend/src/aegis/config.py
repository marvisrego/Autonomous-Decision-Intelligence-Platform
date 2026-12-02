from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", ".env.local"), extra="ignore", case_sensitive=False
    )
    app_env: Literal["development", "test", "production"] = "development"
    execution_mode: Literal["mock", "real_provider"] = "mock"
    business_database_readonly_url: SecretStr = SecretStr("")
    application_database_url: SecretStr = SecretStr("")
    checkpoint_database_url: SecretStr = SecretStr("")
    nvidia_api_key: SecretStr = SecretStr("")
    nvidia_base_url: str = ""
    classifier_model: str = ""
    planner_model: str = ""
    sql_model: str = ""
    worker_model: str = ""
    judge_model: str = ""
    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_base_url: str = ""
    openrouter_model: str = ""
    qdrant_url: str = ""
    qdrant_api_key: SecretStr = SecretStr("")
    qdrant_collection: str = ""
    embedding_model: str = ""
    reranking_model: str = ""
    reranking_url: str = ""
    supabase_url: str = ""
    supabase_publishable_key: str = ""
    supabase_jwt_audience: str = "authenticated"
    allowed_origins: str = "http://localhost:5173"
    artifact_root: Path = Path("artifacts")
    max_active_runs: int = Field(default=1, ge=1, le=4)
    max_query_rows: int = Field(default=10000, ge=1, le=10000)
    query_timeout_ms: int = Field(default=10000, ge=100, le=15000)
    max_provider_rpm: int = Field(default=30, ge=1, le=40)
    max_provider_calls_per_run: int = Field(default=20, ge=1, le=40)
    max_provider_tokens_per_run: int = Field(default=65536, ge=1024, le=262144)
    max_provider_daily_tokens: int = Field(default=250000, ge=1024, le=1000000)
    max_openrouter_daily_calls: int = Field(default=10, ge=0, le=10)
    provider_timeout_seconds: float = Field(default=60, ge=1, le=90)
    fault_injection_enabled: bool = False

    @model_validator(mode="after")
    def validate_mode(self) -> "Settings":
        if self.execution_mode == "real_provider":
            required = (
                self.nvidia_api_key.get_secret_value(),
                self.nvidia_base_url,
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
    def origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
