"""История и live используют один поток публикаций и независимые позиции в БД."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from threading import Event
from time import monotonic

from pydantic import BaseModel
from tenacity import Retrying

from generator.config import GeneratorSettings, Settings
from generator.control import HEARTBEAT_TIMEOUT_SECONDS, GeneratorStatus
from generator.generation.flights import FlightGenerator, FlightRecord, FlightScenario
from generator.models import FlightEvent, FlightSchedule
from generator.repository.base import (
    Positions,
    Repository,
    event_position,
    schedule_position,
)
from generator.retry import retry_policy

logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(UTC)


def build_scenario(settings: GeneratorSettings) -> FlightScenario:
    return FlightScenario(settings.backfill_start, settings.seed, settings.flight_intensity)


class FlightBatch(BaseModel):
    """Одна публикация. При записи обязательно сохранить планы раньше событий."""

    schedule: list[FlightSchedule]
    events: list[FlightEvent]

    def store(self, repository: Repository, retry: Retrying, stop: Event | None = None) -> None:
        if self.schedule:
            retry(repository.insert_schedule, self.schedule)
        if self.events and not (stop and stop.is_set()):
            retry(repository.insert_events, self.events)


class GeneratorService:
    def __init__(
        self,
        *,
        settings: Settings,
        repository: Repository,
        retry: Retrying,
        stop_event: Event,
        publish: Callable[[FlightBatch], None] | None = None,
        clock: Callable[[], datetime] = utc_now,
        timer: Callable[[], float] = monotonic,
        wait: Callable[[float], object] | None = None,
        status: GeneratorStatus | None = None,
    ) -> None:
        self._settings = settings.generator
        self._scenario = build_scenario(self._settings)
        self._generator = FlightGenerator(self._scenario)
        self._repository = repository
        self._retry = retry
        self._stop = stop_event
        self._publish = publish
        self._clock = clock
        self._timer = timer
        self._wait = wait if wait is not None else stop_event.wait
        self._status = status

    def _initialize(self) -> Positions:
        self._retry(self._repository.initialize, self._scenario)
        return self._retry(self._repository.positions)

    def _batch_size(self) -> int:
        return self._status.batch_size if self._status is not None else self._settings.batch_size

    def _send(
        self, batch: list[FlightRecord], saved: Positions, *, drain: bool = False
    ) -> tuple[int, int]:
        plans: list[FlightSchedule] = []
        events: list[FlightEvent] = []
        for row in batch:
            if isinstance(row, FlightSchedule):
                if saved.schedule is None or schedule_position(row) > saved.schedule:
                    plans.append(row)
            elif saved.events is None or event_position(row) > saved.events:
                events.append(row)

        if not (plans or events) or (self._stop.is_set() and not drain):
            return 0, 0
        message = FlightBatch(schedule=plans, events=events)
        if self._publish is not None:
            self._publish(message)
        else:
            # Локальные демо хранилища без брокера.
            message.store(self._repository, self._retry, None if drain else self._stop)
        return len(plans), len(events)

    def _report(self, mode: str, at: datetime, progress: float) -> None:
        if self._status is not None and not self._stop.is_set():
            self._status.update(mode=mode, current_timestamp=at, progress_pct=progress)

    def run(self) -> None:
        history_end = self._clock()
        saved = self._initialize()
        if self._stop.is_set():
            return
        logger.info(
            "Хранилище готово. Загрузка истории с %s по %s", self._scenario.start_at, history_end
        )
        logger.debug("Сохранённые позиции: планы=%s, события=%s", saved.schedule, saved.events)
        cutoff = history_end
        stream = self._generator.stream(lambda: cutoff)
        start = self._scenario.start_at
        span = max((history_end - start).total_seconds(), 1)
        total_plans = total_events = 0
        while not self._stop.is_set() and (batch := stream.read_ready(self._batch_size())):
            plans, events = self._send(batch, saved)
            total_plans += plans
            total_events += events
            last = batch[-1]
            at = last.published_at if isinstance(last, FlightSchedule) else last.event_at
            self._report("backfill", at, min(100, 100 * (at - start).total_seconds() / span))

        if self._stop.is_set():
            logger.info(
                "Публикация истории прервана: отправлено планов=%d, событий=%d",
                total_plans,
                total_events,
            )
            return
        logger.info("История отправлена: планов=%d, событий=%d", total_plans, total_events)
        self._report("realtime", history_end, 100.0)
        logger.info("Переход в режим realtime")
        poll = self._settings.realtime_poll_seconds
        if self._status is not None:
            # Даже при редком опросе просыпаемся до истечения срока heartbeat.
            poll = min(poll, HEARTBEAT_TIMEOUT_SECONDS / 2)
        pending: list[FlightRecord] = []
        deadline: float | None = None
        while not self._stop.is_set() or pending:
            cutoff = self._clock()
            size = self._batch_size()
            if not self._stop.is_set() and len(pending) < size:
                pending.extend(stream.read_ready(size - len(pending)))

            seconds = (stream.next_at - cutoff).total_seconds()
            if pending:
                # UTC определяет видимость строк, монотонные часы — возраст батча.
                if deadline is None:
                    deadline = self._timer() + self._settings.batch_timeout_seconds
                remaining = deadline - self._timer()
                if len(pending) >= size or remaining <= 0 or self._stop.is_set():
                    # Лимит могли уменьшить через /rate во время накопления.
                    self._send(pending[:size], saved, drain=True)
                    del pending[:size]
                    if not pending:
                        deadline = None
                    self._report("realtime", cutoff, 100.0)
                    continue
                seconds = min(seconds, remaining)
            self._wait(min(seconds, poll))
            if self._status is not None:
                self._status.heartbeat()


def build_retry(g: GeneratorSettings) -> Retrying:
    return retry_policy(
        max_attempts=g.retry_max_attempts,
        base_delay=g.retry_base_delay_seconds,
        max_delay=g.retry_max_delay_seconds,
        backoff_factor=g.retry_backoff_factor,
    )
