"""Application settings with fail-fast validation."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Self
from urllib.parse import quote

from pydantic import Field, HttpUrl, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    fresh_subdomain: Annotated[str, Field(min_length=1)] = "domotessas"
    fresh_api_key: SecretStr

    openai_api_key: SecretStr
    openai_model: str = "gpt-5-mini-2025-08-07"
    openai_model_fallback: str = "gpt-4o-mini"

    pg_dsn: SecretStr | None = None
    pg_database: str = "postgres"
    pg_sslmode: str = "require"
    supabase_host: str | None = None
    supabase_user: str | None = None
    supabase_port: int = 6543
    supabase_password: SecretStr | None = None

    outlook_tenant_id: str = ""
    outlook_client_id: str = ""
    outlook_client_secret: SecretStr = SecretStr("")
    outlook_from: str = ""
    outlook_cc: str = "soporte11@domotes.com,soporte4@domotes.com"

    scheduler_cron_hour: int = 16
    scheduler_cron_minute: int = 30

    log_level: str = "INFO"
    sla_horas_agendado: int = 8
    sla_horas_inactividad: int = 16
    timezone: str = "America/Bogota"

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, v: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = v.upper()
        if upper not in allowed:
            raise ValueError(f"log_level must be one of {allowed}, got {v!r}")
        return upper

    @model_validator(mode="after")
    def _build_pg_dsn(self) -> Self:
        if self.pg_dsn and self.pg_dsn.get_secret_value().strip():
            return self
        missing = [
            name
            for name, value in (
                ("SUPABASE_HOST", self.supabase_host),
                ("SUPABASE_USER", self.supabase_user),
                ("SUPABASE_PASSWORD", self.supabase_password),
            )
            if not value
        ]
        if missing:
            raise ValueError(
                "PG_DSN is empty and the Supabase fallback is incomplete; "
                f"missing env vars: {', '.join(missing)}"
            )
        assert self.supabase_password is not None
        encoded_pwd = quote(self.supabase_password.get_secret_value(), safe="")
        encoded_user = quote(self.supabase_user or "", safe="")
        dsn = (
            f"postgresql://{encoded_user}:{encoded_pwd}"
            f"@{self.supabase_host}:{self.supabase_port}"
            f"/{self.pg_database}?sslmode={self.pg_sslmode}"
        )
        object.__setattr__(self, "pg_dsn", SecretStr(dsn))
        return self

    @property
    def fresh_base_url(self) -> str:
        return f"https://{self.fresh_subdomain}.freshservice.com/api/v2"

    @property
    def outlook_cc_list(self) -> list[str]:
        return [addr.strip() for addr in self.outlook_cc.split(",") if addr.strip()]

    @property
    def outlook_credentials_ok(self) -> bool:
        return bool(
            self.outlook_tenant_id
            and self.outlook_client_id
            and self.outlook_client_secret.get_secret_value()
            and self.outlook_from
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


_ = HttpUrl
