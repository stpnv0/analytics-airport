"""Пакетная запись рейсов в ClickHouse для одного писателя на базу."""

from collections.abc import Sequence
from dataclasses import astuple, fields
from functools import cached_property
from typing import Any

import clickhouse_connect
from clickhouse_connect.driver.client import Client
from clickhouse_connect.driver.exceptions import DatabaseError
from clickhouse_connect.driver.query import QueryResult
from pydantic import TypeAdapter

from generator.config import ClickHouseSettings
from generator.generation.catalog import AIRLINES, AIRPORTS
from generator.generation.flights import FlightScenario
from generator.models import FlightEvent, FlightEventType, FlightSchedule

from .base import Positions, StorageError, event_key, new_rows, validate_events

_METADATA = "flight_storage_metadata"
SCHEDULE_COLUMNS = tuple(f.name for f in fields(FlightSchedule))
EVENT_COLUMNS = tuple(f.name for f in fields(FlightEvent))
_PLANS = TypeAdapter(list[FlightSchedule])
_EVENTS = TypeAdapter(list[FlightEvent])


class ClickHouseRepository:
    """Точные повторы пропускаются до INSERT, поэтому MV не получают повторный вклад."""

    def __init__(self, settings: ClickHouseSettings) -> None:
        self._settings = settings
        self._db = f"`{settings.database}`"

    @cached_property
    def _client(self) -> Client:
        return clickhouse_connect.get_client(
            host=self._settings.host,
            port=self._settings.port,
            username=self._settings.user,
            password=self._settings.password,
            database="default",
        )

    def _query(self, sql: str, **parameters: object) -> QueryResult:
        return self._client.query(sql, parameters=parameters, query_tz="UTC", tz_mode="aware")

    def _insert(self, table: str, rows: list[tuple[Any, ...]], columns: Sequence[str]) -> None:
        if not rows:
            return
        try:
            self._client.insert(
                f"{self._db}.{table}", rows, column_names=columns, settings={"async_insert": 0}
            )
        except DatabaseError as exc:
            # Код относится к причине сбоя, а не к MV. Источник уже мог принять строки.
            if "while pushing to view" not in str(exc).lower():
                raise
            raise StorageError(
                f"Ошибка MV при записи {self._db}.{table} ({exc.name}, код {exc.code}). "
                "Требуется сверка исходных строк и почасового агрегата."
            ) from exc

    def initialize(self, scenario: FlightScenario) -> None:
        try:
            self._register_scenario(scenario)
            self._catalog(
                "airports",
                [astuple(a) for a in AIRPORTS],
                ["airport_id", "iata_code", "name", "city", "timezone"],
            )
            self._catalog(
                "airlines", [astuple(a) for a in AIRLINES], ["airline_id", "code", "name"]
            )
        except DatabaseError as exc:
            if exc.code in (60, 81):  # UNKNOWN_TABLE, UNKNOWN_DATABASE
                raise StorageError(
                    f"Не найдена схема в {self._settings.database}. "
                    "Сначала примените clickhouse/init/01-flights.sql к отдельной чистой БД."
                ) from exc
            raise

    def _register_scenario(self, scenario: FlightScenario) -> None:
        rows = self._query(f"SELECT scenario FROM {self._db}.{_METADATA}").result_rows
        if len(rows) > 1:
            raise StorageError(f"В {self._settings.database} найдено несколько сценариев")
        persisted = str(rows[0][0]) if rows else None
        if persisted is not None and persisted != scenario.identity:
            raise StorageError(
                f"Несовместимый сценарий в {self._settings.database}: "
                f"сохранено {persisted!r}, требуется {scenario.identity!r}. "
                "Используйте отдельную чистую БД."
            )

        if persisted is None:
            if (
                self.positions() != Positions()
                or self._query(
                    f"SELECT 1 FROM {self._db}.flight_departures_hourly LIMIT 1"
                ).row_count
            ):
                raise StorageError(
                    f"В {self._settings.database} есть данные без сохранённого сценария. "
                    "Используйте отдельную чистую БД."
                )
            self._insert(_METADATA, [(scenario.identity,)], ["scenario"])

    def _catalog(self, table: str, rows: list[tuple[Any, ...]], columns: list[str]) -> None:
        stored = self._query(f"SELECT {', '.join(columns)} FROM {self._db}.{table}").result_rows
        by_id = {row[0]: tuple(row) for row in stored}
        allowed = {row[0] for row in rows}
        if len(by_id) != len(stored) or by_id.keys() - allowed:
            raise StorageError(f"Несовместимый справочник {self._db}.{table}")
        self._insert(table, new_rows(rows, by_id, lambda row: row[0]), columns)

    def positions(self) -> Positions:
        plan = self._query(f"""
            SELECT published_at, flight_id FROM {self._db}.flight_schedule
            ORDER BY published_at DESC, flight_id DESC LIMIT 1
        """).first_row
        event = self._query(f"""
            SELECT event_at, flight_id, event_type FROM {self._db}.flight_events
            ORDER BY event_at DESC, flight_id DESC, event_type DESC LIMIT 1
        """).first_row
        return Positions(
            (plan[0], plan[1]) if plan else None,
            (event[0], event[1], event[2]) if event else None,
        )

    def _plans(self, ids: list[str]) -> dict[str, FlightSchedule]:
        result = self._query(
            f"""
            SELECT {", ".join(SCHEDULE_COLUMNS)} FROM {self._db}.flight_schedule
            WHERE flight_id IN {{ids:Array(String)}}
        """,
            ids=ids,
        )
        plans = _PLANS.validate_python(result.named_results())
        return {plan.flight_id: plan for plan in plans}

    def _events(self, ids: list[str]) -> dict[tuple[str, FlightEventType], FlightEvent]:
        result = self._query(
            f"""
            SELECT {", ".join(EVENT_COLUMNS)} FROM {self._db}.flight_events
            WHERE flight_id IN {{ids:Array(String)}}
        """,
            ids=ids,
        )
        events = _EVENTS.validate_python(result.named_results())
        return {event_key(event): event for event in events}

    def insert_schedule(self, rows: Sequence[FlightSchedule]) -> None:
        if not rows:
            return
        stored = self._plans(sorted({row.flight_id for row in rows}))
        fresh = new_rows(rows, stored, lambda row: row.flight_id)
        self._insert("flight_schedule", [astuple(row) for row in fresh], SCHEDULE_COLUMNS)

    def insert_events(self, rows: Sequence[FlightEvent]) -> None:
        if not rows:
            return
        stored = self._events(sorted({row.flight_id for row in rows}))
        fresh = new_rows(rows, stored, event_key)
        if not fresh:
            return

        plans = self._plans(sorted({row.flight_id for row in fresh}))
        validate_events(fresh, plans, stored)
        self._insert("flight_events", [astuple(row) for row in fresh], EVENT_COLUMNS)
