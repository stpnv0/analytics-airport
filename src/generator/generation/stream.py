"""Порядок публикаций и доступность записей по часам. Без генерации и записи в БД."""

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from heapq import heappop, heappush, merge

from generator.models import FlightEvent, FlightSchedule

FlightRecord = FlightSchedule | FlightEvent


@dataclass(frozen=True, slots=True)
class Flight:
    plan: FlightSchedule
    events: tuple[FlightEvent, ...]


def publication_key(flight: Flight) -> tuple[datetime, str]:
    return flight.plan.published_at, flight.plan.flight_id


def merge_records(sources: Iterable[Iterator[Flight]]) -> Iterator[FlightRecord]:
    """Объединяет упорядоченные по публикации рейсы разных аэропортов и их события."""
    pending: list[tuple[datetime, str, FlightEvent]] = []
    for flight in merge(*sources, key=publication_key):
        # Сначала планы при равных временах; у событий одного рейса времена различны.
        while pending and pending[0][0] < flight.plan.published_at:
            yield heappop(pending)[2]
        yield flight.plan
        for event in flight.events:
            heappush(pending, (event.event_at, event.flight_id, event))


def _visible_at(record: FlightRecord) -> datetime:
    return record.published_at if isinstance(record, FlightSchedule) else record.event_at


class FlightStream:
    """Буфер чтения для истории и live, не выполняет запись, ожидание или retry."""

    def __init__(self, records: Iterator[FlightRecord], clock: Callable[[], datetime]) -> None:
        self._records = records
        self._clock = clock
        self._next = next(records)

    @property
    def next_at(self) -> datetime:
        """Ближайшее время публикации или события, включая ещё не доступные строки."""
        return _visible_at(self._next)

    def read_ready(self, batch_size: int) -> list[FlightRecord]:
        """Читает до ``batch_size`` строк с временем не позже одного снимка часов."""
        if batch_size < 1:
            raise ValueError("Размер батча должен быть положительным")
        now = self._clock()
        batch: list[FlightRecord] = []
        while len(batch) < batch_size and self.next_at <= now:
            batch.append(self._next)
            self._next = next(self._records)
        return batch
