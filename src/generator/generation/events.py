"""Фактические события по плану и решению о вылете."""

from datetime import timedelta
from random import Random

from generator.models import FlightEvent, FlightEventType, FlightSchedule

from .catalog import ROUTES
from .operations import Cancellation, Departure

_WEEKDAY_LOAD = (0.04, -0.035, -0.025, -0.01, 0.055, -0.015, 0.035)


class EventGenerator:
    def __init__(self, seed: int) -> None:
        self._route_load = {
            (r.departure_airport_id, r.arrival_airport_id): Random(
                f"{seed}/route-load/{r.departure_airport_id}/{r.arrival_airport_id}"
            ).uniform(0.67, 0.88)
            for r in ROUTES
        }

    def generate(
        self,
        plan: FlightSchedule,
        decision: Departure | Cancellation,
        weekday: int,
        event_rng: Random,
        load_rng: Random,
    ) -> tuple[FlightEvent, ...]:
        if isinstance(decision, Cancellation):
            at = plan.scheduled_departure_at - timedelta(minutes=event_rng.randint(25, 180))
            event = FlightEvent(
                plan.flight_id,
                FlightEventType.CANCELLED,
                at,
                event_airport_id=plan.departure_airport_id,
                disruption_reason=decision.reason,
            )
            return (event,)

        offset = decision.offset_minutes
        dep = plan.scheduled_departure_at + timedelta(minutes=offset)
        # В полёте наверстываем треть задержки, но не больше 35 минут.
        recovered = min(offset // 3, 35) if offset > 0 else 0
        arrival_offset = offset - recovered + event_rng.randint(-15, 12)
        arr = plan.scheduled_arrival_at + timedelta(minutes=arrival_offset)

        route = plan.departure_airport_id, plan.arrival_airport_id
        # При этих диапазонах загрузка всегда от 57,5% до 99,5%.
        load = self._route_load[route] + _WEEKDAY_LOAD[weekday] + load_rng.uniform(-0.06, 0.06)
        passengers = round(plan.seat_capacity * load)
        return (
            FlightEvent(
                plan.flight_id,
                FlightEventType.DEPARTED,
                dep,
                event_airport_id=plan.departure_airport_id,
                disruption_reason=decision.reason,
            ),
            FlightEvent(
                plan.flight_id,
                FlightEventType.ARRIVED,
                arr,
                event_airport_id=plan.arrival_airport_id,
                passenger_count=passengers,
            ),
        )
