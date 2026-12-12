"""Конфигурация генератора.

Настройки читаются из переменных окружения (префиксы ``GENERATOR_*`` для самого
генератора и ``CLICKHOUSE_*`` для подключения к БД) и из файла ``.env``.

Конфигурация — единственная точка правды обо всех «ручках» системы. Разделение
на два объекта (генератор / БД) держит независимые группы настроек отдельно.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from generator.generation.flights import DEFAULT_INTENSITY, MAX_INTENSITY, MIN_INTENSITY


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


class GeneratorSettings(BaseSettings):
    """Настройки генератора (префикс ``GENERATOR_*``)."""

    model_config = SettingsConfigDict(
        env_prefix="GENERATOR_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Генерация: бэкфилл + realtime -----------------------------------------
    batch_size: int = Field(
        default=1000, ge=1, description="Максимум строк в батче публикации"
    )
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
        default=DEFAULT_INTENSITY,
        ge=MIN_INTENSITY,
        le=MAX_INTENSITY,
        allow_inf_nan=False,
        description="Множитель числа запланированных вылетов на аэропорт и местные сутки",
    )

    # --- Логирование ---------------------------------------------------------
    log_level: str = Field(default="INFO", description="Уровень логирования")

    # --- Retry: устойчивость к отказам БД --------------------------------------
    retry_max_attempts: int = Field(default=5, ge=1)
    retry_base_delay_seconds: float = Field(default=0.5, ge=0.0)
    retry_max_delay_seconds: float = Field(default=30.0, ge=0.0)
    retry_backoff_factor: float = Field(default=2.0, ge=1.0)

    # --- Control plane: рантайм-управление скоростью (0 = выключено) -------------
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
