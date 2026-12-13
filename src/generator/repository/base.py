"""Порт хранилища и общие правила повторной записи (один писатель на БД)."""

from collections import ChainMap
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from generator.generation.flights import FlightScenario
from generator.models import FlightEvent, FlightEventType, FlightSchedule

# Для рейса разных типов событий с одним временем быть не может. Третий
# компонент всё равно явно задаёт порядок по полному логическому ключу.
type SchedulePosition = tuple[datetime, str]
type EventPosition = tuple[datetime, str, str]


@dataclass(frozen=True, slots=True)
class Positions:
    schedule: SchedulePosition | None = None
    events: EventPosition | None = None


class StorageError(ValueError):
    """Несовместимая схема, сценарий или конфликт данных; повтор не исправит."""


def schedule_position(row: FlightSchedule) -> SchedulePosition:
    return row.published_at, row.flight_id


def event_position(row: FlightEvent) -> EventPosition:
    return row.event_at, row.flight_id, row.event_type.value


def event_key(row: FlightEvent) -> tuple[str, FlightEventType]:
    return row.flight_id, row.event_type


class Repository(Protocol):
    """Расписание всегда записывается до событий, позиции читаются независимо."""

    def initialize(self, scenario: FlightScenario) -> None: ...
    def positions(self) -> Positions: ...
    def insert_schedule(self, rows: Sequence[FlightSchedule]) -> None: ...
    def insert_events(self, rows: Sequence[FlightEvent]) -> None: ...


def new_rows[T, K](rows: Iterable[T], stored: Mapping[K, T], key: Callable[[T], K]) -> list[T]:
    """Отличает точный повтор (пропускаем) от изменения уже записанного ключа."""
    seen: dict[K, T] = {}
    for row in rows:
        ident = key(row)
        previous = stored.get(ident, seen.get(ident))
        if previous is None:
            seen[ident] = row
        elif previous != row:
            raise StorageError(f"Конфликт данных для ключа {ident!r}")
    return list(seen.values())


def validate_events(
    rows: Sequence[FlightEvent],
    plans: Mapping[str, FlightSchedule],
    previous: dict[tuple[str, FlightEventType], FlightEvent],
) -> None:
    events = ChainMap({event_key(e): e for e in rows}, previous)
    for event in rows:
        flight_id = event.flight_id
        plan = plans.get(flight_id)
        if plan is None:
            raise StorageError(f"Событие без опубликованного плана: {flight_id}")
        if event.event_airport_id != plan.airport_for_event(event.event_type):
            raise StorageError(f"Неверный аэропорт события {event.event_type}: {flight_id}")

        dep = events.get((flight_id, FlightEventType.DEPARTED))
        if dep and (flight_id, FlightEventType.CANCELLED) in events:
            raise StorageError(f"Недопустимая отмена: {flight_id}")
        if event.event_type == FlightEventType.ARRIVED and (
            dep is None
            or event.event_at <= dep.event_at
            or event.passenger_count is None
            or event.passenger_count > plan.seat_capacity
        ):
            raise StorageError(f"Недопустимый прилёт: {flight_id}")
