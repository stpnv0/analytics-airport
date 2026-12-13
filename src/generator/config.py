"""Конфигурация генератора.

Переменные окружения и .env: GENERATOR_*, CLICKHOUSE_* и RABBITMQ_*.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ClickHouseSettings(BaseSettings):
    """Подключение к ClickHouse (префикс ``CLICKHOUSE_*``)."""

    model_config = SettingsConfigDict(
        env_prefix="CLICKHOUSE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    host: str = Field(default="localhost")
    port: int = Field(default=8123, ge=1, le=65535)
    database: str = Field(default="flights", pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    user: str = Field(default="default")
    password: str = Field(default="")


class RabbitMQSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RABBITMQ_", env_file=".env", extra="ignore")

    host: str = "localhost"
    port: int = Field(default=5672, ge=1, le=65535)
    user: str = Field(default="flights", min_length=1)
    password: SecretStr = Field(default=SecretStr(""), min_length=1)
    queue: str = Field(default="flights.queue", min_length=1)


class GeneratorSettings(BaseSettings):
    """Настройки генератора (префикс ``GENERATOR_*``)."""

    model_config = SettingsConfigDict(
        env_prefix="GENERATOR_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    batch_size: int = Field(default=1000, ge=1, description="Максимум строк в батче публикации")
    batch_timeout_seconds: float = Field(
        default=60.0,
        gt=0,
        allow_inf_nan=False,
        description="Максимальное время накопления live-батча с первой строки, секунды",
    )
    backfill_start: datetime = Field(
        default=datetime(2025, 1, 1, tzinfo=UTC),
        description="Начало публикаций (без зоны считается UTC)",
    )
    realtime_poll_seconds: float = Field(
        default=1.0,
        gt=0,
        allow_inf_nan=False,
        description="Максимальный интервал между проверками часов live",
    )
    seed: int = Field(default=42, description="Seed для воспроизводимости генерации")
    flight_intensity: float = Field(
        default=1.0,
        ge=0.25,
        le=2.0,
        allow_inf_nan=False,
        description="Множитель числа запланированных вылетов на аэропорт и местные сутки",
    )

    log_level: str = Field(default="INFO", description="Уровень логирования")

    retry_max_attempts: int = Field(default=5, ge=1)
    retry_base_delay_seconds: float = Field(default=0.5, ge=0.0)
    retry_max_delay_seconds: float = Field(default=30.0, ge=0.0)
    retry_backoff_factor: float = Field(default=2.0, ge=1.0)

    control_host: str = Field(
        default="0.0.0.0", description="Адрес, на котором слушать control-endpoint"
    )
    control_port: int = Field(
        default=0, ge=0, le=65535, description="Порт control-endpoint (0 = не запускать)"
    )

    @field_validator("backfill_start")
    @classmethod
    def normalize_start(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class Settings:
    """Единая точка доступа к конфигурации всего генератора."""

    generator: GeneratorSettings
    clickhouse: ClickHouseSettings


def get_settings() -> Settings:
    return Settings(generator=GeneratorSettings(), clickhouse=ClickHouseSettings())
