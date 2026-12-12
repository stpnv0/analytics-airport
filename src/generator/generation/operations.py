"""Условия в аэропорту определяют, состоится ли вылет и на сколько он сдвинется."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from random import Random

from generator.models import DisruptionReason

WINDOW_HOURS = 6


@dataclass(frozen=True, slots=True)
class Departure:
    offset_minutes: int
    reason: DisruptionReason | None = None


@dataclass(frozen=True, slots=True)
class Cancellation:
    reason: DisruptionReason


class OperationsStrategy(ABC):
    @abstractmethod
    def decide(self, hour: int, rng: Random) -> Departure | Cancellation:
        """Решение для одного рейса по местному часу планового вылета."""


class NormalOperations(OperationsStrategy):
    def decide(self, hour: int, rng: Random) -> Departure | Cancellation:
        if rng.random() < 0.025:
            if rng.random() < 0.17:
                return Cancellation(DisruptionReason.TECHNICAL)
            return Departure(rng.randint(20, 150), DisruptionReason.TECHNICAL)

        late_inbound_chance = 0.055 if hour >= 12 else 0.021
        if rng.random() < late_inbound_chance:
            return Departure(rng.randint(15, 100), DisruptionReason.LATE_INBOUND)

        peak = 7 <= hour <= 9 or 16 <= hour <= 19
        if rng.random() < (0.05 if peak else 0.018):
            return Departure(rng.randint(15, 55), DisruptionReason.AIR_TRAFFIC)

        return Departure(rng.randint(-8, 14))


class BadWeatherOperations(OperationsStrategy):
    def __init__(self, normal: OperationsStrategy) -> None:
        self._normal = normal

    def decide(self, hour: int, rng: Random) -> Departure | Cancellation:
        if rng.random() >= 0.52:
            return self._normal.decide(hour, rng)
        if rng.random() < 0.16:
            return Cancellation(DisruptionReason.WEATHER)
        return Departure(rng.randint(20, 180), DisruptionReason.WEATHER)


_NORMAL = NormalOperations()
_BAD_WEATHER = BadWeatherOperations(_NORMAL)


def operations_for_day(key: str) -> list[OperationsStrategy]:
    """Рейсы одного аэропорта в одном шестичасовом окне делят общие условия."""
    return [
        _BAD_WEATHER if Random(f"{key}/{i}").random() < 0.05 else _NORMAL
        for i in range(24 // WINDOW_HOURS)
    ]
