"""Доменные модели без зависимости от генератора и хранилища."""

from __future__ import annotations

import enum
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

PLAN_LEAD_TIME = timedelta(hours=24)


def as_utc(at: datetime) -> datetime:
    if at.utcoffset() is None:
        raise ValueError("Временная метка должна содержать часовой пояс")
    return at.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class Airport:
    airport_id: int
    iata_code: str
    name: str
    city: str
    timezone: str


@dataclass(frozen=True, slots=True)
class Airline:
    airline_id: int
    code: str
    name: str


@dataclass(frozen=True, slots=True)
class FlightSchedule:
    flight_id: str
    departure_airport_id: int
    arrival_airport_id: int
    airline_id: int
    published_at: datetime
    scheduled_departure_at: datetime
    scheduled_arrival_at: datetime
    aircraft_type: str
    seat_capacity: int

    def __post_init__(self) -> None:
        for field in ("published_at", "scheduled_departure_at", "scheduled_arrival_at"):
            object.__setattr__(self, field, as_utc(getattr(self, field)))
        if self.published_at != self.scheduled_departure_at - PLAN_LEAD_TIME:
            raise ValueError("План публикуется ровно за 24 часа до вылета")
        if self.scheduled_arrival_at <= self.scheduled_departure_at:
            raise ValueError("Плановый прилёт должен быть позже вылета")
        if self.departure_airport_id == self.arrival_airport_id or self.seat_capacity <= 0:
            raise ValueError("Нужны разные аэропорты и положительная вместимость")

    def airport_for_event(self, event_type: FlightEventType) -> int:
        return (
            self.arrival_airport_id if event_type == FlightEventType.ARRIVED
            else self.departure_airport_id
        )


class FlightEventType(enum.StrEnum):
    DEPARTED = "departed"
    ARRIVED = "arrived"
    CANCELLED = "cancelled"


class DisruptionReason(enum.StrEnum):
    WEATHER = "weather"
    TECHNICAL = "technical"
    LATE_INBOUND = "late_inbound"
    AIR_TRAFFIC = "air_traffic"


@dataclass(frozen=True, slots=True)
class FlightEvent:
    flight_id: str
    event_type: FlightEventType
    event_at: datetime
    event_airport_id: int
    passenger_count: int | None = None
    disruption_reason: DisruptionReason | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "event_at", as_utc(self.event_at))
        if self.event_airport_id <= 0:
            raise ValueError("ID аэропорта события должен быть положительным")
        if self.event_type == FlightEventType.ARRIVED:
            if self.passenger_count is None or self.passenger_count < 0:
                raise ValueError("Для прилёта нужно неотрицательное число пассажиров")
            if self.disruption_reason is not None:
                raise ValueError("Для прилёта причина сбоя не задаётся")
        elif self.passenger_count is not None:
            raise ValueError("Число пассажиров задаётся только для прилёта")
        if self.event_type == FlightEventType.CANCELLED and self.disruption_reason is None:
            raise ValueError("Для отмены нужна причина")

