"""Сборка сценария рейса из расписания, условий в аэропорту и фактических событий."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from random import Random

from generator.models import Airport

from .catalog import AIRPORTS
from .events import EventGenerator
from .operations import WINDOW_HOURS, OperationsStrategy, operations_for_day
from .schedule import DepartureSlot, ScheduleGenerator
from .stream import Flight, FlightRecord, FlightStream, merge_records, publication_key

__all__ = ["FlightGenerator", "FlightRecord", "FlightScenario", "FlightStream"]

DEFAULT_SEED = 42
DEFAULT_INTENSITY = 1.0
MIN_INTENSITY = 0.25
MAX_INTENSITY = 2.0
_DAY = timedelta(days=1)


@dataclass(frozen=True, slots=True)
class FlightScenario:
    """``start_at`` — нижняя граница публикации плана, не момент запуска процесса."""

    start_at: datetime
    seed: int = DEFAULT_SEED
    intensity: float = DEFAULT_INTENSITY

    def __post_init__(self) -> None:
        if not MIN_INTENSITY <= self.intensity <= MAX_INTENSITY:
            raise ValueError(f"Интенсивность должна быть от {MIN_INTENSITY} до {MAX_INTENSITY}")
        object.__setattr__(self, "start_at", self.start_at.astimezone(UTC))
        object.__setattr__(self, "intensity", float(self.intensity))

    @property
    def identity(self) -> str:
        # Эта метка хранится в ClickHouse и входит в пространство имён flight_id.
        return f"{self.seed}/{self.start_at.isoformat()}/intensity={self.intensity}"


class FlightGenerator:
    """Создаёт рейсы независимо от часов публикации и размера батча."""

    def __init__(self, scenario: FlightScenario) -> None:
        self._seed = scenario.seed
        self._schedule = ScheduleGenerator(scenario.start_at, scenario.intensity, scenario.identity)
        self._events = EventGenerator(scenario.seed)

    def generate(self, slot: DepartureSlot, operations: OperationsStrategy) -> Flight:
        # В отличие от flight_id, ключ слота не зависит от начала сценария.
        plan_rng = Random(f"{self._seed}/plan/{slot.key}")
        event_rng = Random(f"{self._seed}/events/{slot.key}")
        load_rng = Random(f"{self._seed}/load/{slot.key}")
        plan = self._schedule.generate(slot, plan_rng)
        decision = operations.decide(slot.local_time.hour, event_rng)
        events = self._events.generate(
            plan, decision, slot.local_time.weekday(), event_rng, load_rng
        )
        return Flight(plan, events)

    def stream(self, clock: Callable[[], datetime]) -> FlightStream:
        """Каждый вызов создаёт новый поток с начала сценария, без сохранения позиции."""
        sources = (self._airport_flights(airport) for airport in AIRPORTS)
        return FlightStream(merge_records(sources), clock)

    def _airport_flights(self, airport: Airport) -> Iterator[Flight]:
        day = self._schedule.first_day(airport)
        while True:
            rng = Random(f"{self._seed}/day/{airport.airport_id}/{day}")
            windows = operations_for_day(f"{self._seed}/weather/{airport.airport_id}/{day}")
            flights = []
            for slot in self._schedule.slots(airport, day, rng):
                operations = windows[slot.local_time.hour // WINDOW_HOURS]
                flights.append(self.generate(slot, operations))
            yield from sorted(flights, key=publication_key)
            day += _DAY
