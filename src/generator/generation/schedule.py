"""Местное расписание аэропорта и план одного рейса в UTC."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from random import Random
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from generator.models import PLAN_LEAD_TIME, Airport, FlightSchedule

from .catalog import AIRPORTS, DAILY_DEPARTURE_RANGES, FLEETS, HUBS, ROUTES, Aircraft

# Местные часы: утренний и вечерний пики, ночью остаются единичные вылеты.
_HOUR_WEIGHTS = (
    0.24,
    0.16,
    0.12,
    0.12,
    0.20,
    0.65,
    1.35,
    1.75,
    1.90,
    1.65,
    1.40,
    1.30,
    1.20,
    1.25,
    1.30,
    1.40,
    1.60,
    1.80,
    1.85,
    1.60,
    1.25,
    0.95,
    0.65,
    0.40,
)
_WEEKDAY_VOLUME = (1.03, 0.94, 0.96, 1.00, 1.12, 0.89, 1.06)


@dataclass(frozen=True, slots=True)
class DepartureSlot:
    key: str
    airport_id: int
    local_time: datetime


def _pick_aircraft(airport_id: int, minutes: int, rng: Random) -> tuple[int, Aircraft]:
    """Сначала выбираем перевозчика с подходящими бортами, затем один из них."""
    fleets = {
        airline: [plane for plane in fleet if minutes <= plane.max_route_minutes]
        for airline, fleet in FLEETS.items()
    }
    airlines = [airline for airline, fleet in fleets.items() if fleet]
    home = HUBS.get(airport_id, ())
    weights = [3 if airline in home else 1 for airline in airlines]
    carrier = rng.choices(airlines, weights)[0]
    return carrier, rng.choice(fleets[carrier])


class ScheduleGenerator:
    def __init__(self, start_at: datetime, intensity: float, identity: str) -> None:
        self._first_departure = start_at + PLAN_LEAD_TIME
        self._intensity = intensity
        self._namespace = uuid5(NAMESPACE_URL, f"realtime-analytics/flight-schedule/{identity}")
        self._outbound = {
            a.airport_id: tuple(r for r in ROUTES if r.departure_airport_id == a.airport_id)
            for a in AIRPORTS
        }

    def first_day(self, airport: Airport) -> date:
        return self._first_departure.astimezone(ZoneInfo(airport.timezone)).date()

    def slots(self, airport: Airport, day: date, rng: Random) -> Iterator[DepartureSlot]:
        """Время плановых вылетов за местные сутки с учётом роста в первые три недели."""
        zone = ZoneInfo(airport.timezone)
        age = (day - self.first_day(airport)).days
        base = rng.randint(*DAILY_DEPARTURE_RANGES[airport.airport_id])
        ramp = 0.55 + 0.45 * min(age / 21, 1)
        size = round(base * ramp * _WEEKDAY_VOLUME[day.weekday()] * self._intensity)
        # Час и минуту выбираем вместе, чтобы число слотов не сдвигало их времена.
        for index in range(size):
            hour = rng.choices(range(24), _HOUR_WEIGHTS)[0]
            local_time = datetime.combine(day, time(hour, rng.randrange(60)), zone)
            if local_time < self._first_departure:
                continue
            key = f"{airport.airport_id}/{day}/{index}"
            yield DepartureSlot(key, airport.airport_id, local_time)

    def generate(self, slot: DepartureSlot, rng: Random) -> FlightSchedule:
        departure = slot.local_time.astimezone(UTC)
        routes = self._outbound[slot.airport_id]
        route = rng.choices(routes, [r.weight for r in routes])[0]
        minutes = route.typical_minutes + rng.randint(-10, 10)
        airline_id, plane = _pick_aircraft(slot.airport_id, minutes, rng)
        return FlightSchedule(
            flight_id=str(uuid5(self._namespace, slot.key)),
            departure_airport_id=slot.airport_id,
            arrival_airport_id=route.arrival_airport_id,
            airline_id=airline_id,
            published_at=departure - PLAN_LEAD_TIME,
            scheduled_departure_at=departure,
            scheduled_arrival_at=departure + timedelta(minutes=minutes),
            aircraft_type=plane.kind,
            seat_capacity=plane.seats,
        )
