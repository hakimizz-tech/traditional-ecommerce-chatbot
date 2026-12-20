from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Annotated, Any

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_PROVIDER_SLUG_RE = re.compile(r"\A[a-z0-9][a-z0-9_\-]{0,63}\Z")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    app_env: str = Field(default="development", alias="APP_ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    aws_region: str = Field(default="af-south-1", alias="AWS_REGION")

    active_flow_version: str = Field(default="2026.12.1", alias="ACTIVE_FLOW_VERSION")
    flows_dir: str = Field(default="flows", alias="FLOWS_DIR")

    database_url: SecretStr = Field(
        default=SecretStr("postgresql+asyncpg://chatbot:chatbot@localhost:5432/chatbot"),
        alias="DATABASE_URL",
    )
    db_pool_size: int = Field(default=10, ge=1, le=100, alias="DB_POOL_SIZE")
    db_max_overflow: int = Field(default=20, ge=0, le=100, alias="DB_MAX_OVERFLOW")

    valkey_session_url: SecretStr = Field(
        default=SecretStr("valkey://localhost:6379/0"),
        alias="VALKEY_SESSION_URL",
    )
    valkey_cache_url: SecretStr = Field(
        default=SecretStr("valkey://localhost:6379/1"),
        alias="VALKEY_CACHE_URL",
    )
    valkey_max_connections: int = Field(default=50, ge=5, le=500, alias="VALKEY_MAX_CONNECTIONS")

    courier_queue_url: str = Field(
        default="http://localhost:4566/000000000000/courier-events",
        alias="COURIER_QUEUE_URL",
    )
    courier_dlq_url: str = Field(
        default="http://localhost:4566/000000000000/courier-events-dlq",
        alias="COURIER_DLQ_URL",
    )
    events_queue_url: str = Field(
        default="http://localhost:4566/000000000000/chat-events",
        alias="EVENTS_QUEUE_URL",
    )
    events_dlq_url: str = Field(
        default="http://localhost:4566/000000000000/chat-events-dlq",
        alias="EVENTS_DLQ_URL",
    )

    catalog_api_url: str = Field(default="http://localhost:9001", alias="CATALOG_API_URL")
    inventory_api_url: str = Field(default="http://localhost:9002", alias="INVENTORY_API_URL")
    oms_api_url: str = Field(default="http://localhost:9003", alias="OMS_API_URL")
    courier_api_url: str = Field(default="http://localhost:9004", alias="COURIER_API_URL")

    jwt_public_key: SecretStr = Field(default=SecretStr(""), alias="JWT_PUBLIC_KEY")
    jwks_url: str = Field(default="", alias="JWKS_URL")

    webhook_hmac_secret_current: SecretStr = Field(
        default=SecretStr("dev-current-secret"),
        alias="WEBHOOK_HMAC_SECRET_CURRENT",
    )
    webhook_hmac_secret_previous: SecretStr = Field(
        default=SecretStr(""),
        alias="WEBHOOK_HMAC_SECRET_PREVIOUS",
    )
    allowed_webhook_providers: Annotated[frozenset[str], NoDecode] = Field(
        default_factory=frozenset,
        alias="ALLOWED_WEBHOOK_PROVIDERS",
    )

    otp_hmac_secret: SecretStr = Field(
        default=SecretStr("dev-otp-hmac-secret"),
        alias="OTP_HMAC_SECRET",
    )
    otp_max_attempts: int = Field(default=3, ge=1, le=5, alias="OTP_MAX_ATTEMPTS")
    otp_ttl_seconds: int = Field(default=900, ge=60, le=3600, alias="OTP_TTL_SECONDS")
    otp_rate_limit_per_phone_hour: int = Field(
        default=5, ge=1, le=20, alias="OTP_RATE_LIMIT_PER_PHONE_HOUR"
    )
    otp_rate_limit_per_ip_hour: int = Field(
        default=20, ge=1, le=100, alias="OTP_RATE_LIMIT_PER_IP_HOUR"
    )
    sms_daily_cap: int = Field(default=1000, ge=10, le=100_000, alias="SMS_DAILY_CAP")

    session_ttl_seconds: int = Field(default=1800, ge=60, le=86_400, alias="SESSION_TTL_SECONDS")
    idempotency_ttl_seconds: int = Field(
        default=120, ge=10, le=3600, alias="IDEMPOTENCY_TTL_SECONDS"
    )
    rate_limit_per_session_per_min: int = Field(
        default=60, ge=5, le=600, alias="RATE_LIMIT_PER_SESSION_PER_MIN"
    )

    catalog_cache_ttl_seconds: int = Field(
        default=3600, ge=30, le=86_400, alias="CATALOG_CACHE_TTL_SECONDS"
    )
    stock_cache_ttl_seconds: int = Field(
        default=45, ge=5, le=600, alias="STOCK_CACHE_TTL_SECONDS"
    )
    tracking_cache_ttl_seconds: int = Field(
        default=180, ge=10, le=3600, alias="TRACKING_CACHE_TTL_SECONDS"
    )

    request_deadline_ms: int = Field(default=1200, ge=200, le=5000, alias="REQUEST_DEADLINE_MS")
    integration_timeout_ms: int = Field(default=450, ge=100, le=2000, alias="INTEGRATION_TIMEOUT_MS")
    integration_backoff_ms: int = Field(default=50, ge=10, le=500, alias="INTEGRATION_BACKOFF_MS")
    integration_retry_timeout_ms: int = Field(
        default=500, ge=100, le=2000, alias="INTEGRATION_RETRY_TIMEOUT_MS"
    )

    @field_validator("allowed_webhook_providers", mode="before")
    @classmethod
    def parse_allowed_webhook_providers(cls, value: Any) -> frozenset[str]:
        if value is None:
            return frozenset()
        raw_items: list[Any]
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return frozenset()
            if stripped.startswith("["):
                try:
                    parsed = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    raise ValueError("ALLOWED_WEBHOOK_PROVIDERS JSON must be a valid list") from exc
                if not isinstance(parsed, list):
                    raise ValueError("ALLOWED_WEBHOOK_PROVIDERS JSON must be a list of strings")
                raw_items = parsed
            else:
                raw_items = stripped.split(",")
        elif isinstance(value, (set, frozenset, list, tuple)):
            raw_items = list(value)
        else:
            raise ValueError("ALLOWED_WEBHOOK_PROVIDERS must be a comma-separated string or collection")

        normalized: set[str] = set()
        for item in raw_items:
            if not isinstance(item, str):
                raise ValueError("Each webhook provider slug must be a string")
            slug = item.strip().lower()
            if not slug:
                continue
            if not _PROVIDER_SLUG_RE.fullmatch(slug):
                raise ValueError(f"Invalid webhook provider slug: '{slug}'")
            normalized.add(slug)
        return frozenset(normalized)

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() in {"production", "prod"}

    @model_validator(mode="after")
    def validate_production_guards(self) -> Settings:
        if not self.is_production:
            return self

        session_url = self.valkey_session_url.get_secret_value()
        cache_url = self.valkey_cache_url.get_secret_value()
        if not session_url.startswith(("valkeys://", "rediss://")):
            raise ValueError("VALKEY_SESSION_URL must use TLS (valkeys:// or rediss://) in production")
        if not cache_url.startswith(("valkeys://", "rediss://")):
            raise ValueError("VALKEY_CACHE_URL must use TLS (valkeys:// or rediss://) in production")

        if not self.jwt_public_key.get_secret_value() and not self.jwks_url:
            raise ValueError("Either JWT_PUBLIC_KEY or JWKS_URL must be configured in production")

        hmac_current = self.webhook_hmac_secret_current.get_secret_value()
        if not hmac_current or hmac_current == "dev-current-secret":
            raise ValueError("WEBHOOK_HMAC_SECRET_CURRENT must be set to a real secret in production")

        otp_secret = self.otp_hmac_secret.get_secret_value()
        if not otp_secret or otp_secret == "dev-otp-hmac-secret":
            raise ValueError("OTP_HMAC_SECRET must be set to a real secret in production")

        worst_case_ms = (
            self.integration_timeout_ms
            + self.integration_backoff_ms
            + self.integration_retry_timeout_ms
        )
        if worst_case_ms >= self.request_deadline_ms:
            raise ValueError("Integration timeout + backoff + retry must be less than REQUEST_DEADLINE_MS")

        return self


@lru_cache(maxsize=1)
def load_settings() -> Settings:
    return Settings()
