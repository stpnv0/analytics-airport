"""Модельная сеть из приложения к docs/flight-domain.md."""

from dataclasses import dataclass
from types import MappingProxyType

from generator.models import Airline, Airport

_AIRPORT_ROWS = (
    (Airport(1, "SVO", "Шереметьево", "Москва", "Europe/Moscow"), (260, 280)),
    (Airport(2, "LED", "Пулково", "Санкт-Петербург", "Europe/Moscow"), (130, 140)),
    (Airport(3, "IKT", "Иркутск", "Иркутск", "Asia/Irkutsk"), (18, 22)),
    (Airport(4, "KZN", "Казань", "Казань", "Europe/Moscow"), (35, 40)),
    (Airport(5, "AER", "Сочи", "Сочи", "Europe/Moscow"), (85, 95)),
    (Airport(6, "SVX", "Кольцово", "Екатеринбург", "Asia/Yekaterinburg"), (50, 55)),
    (Airport(7, "OVB", "Толмачёво", "Новосибирск", "Asia/Novosibirsk"), (55, 60)),
    (Airport(8, "KJA", "Красноярск", "Красноярск", "Asia/Krasnoyarsk"), (20, 25)),
    (Airport(9, "VVO", "Кневичи", "Владивосток", "Asia/Vladivostok"), (14, 18)),
    (Airport(10, "KGD", "Храброво", "Калининград", "Europe/Kaliningrad"), (35, 40)),
    (Airport(11, "UFA", "Уфа", "Уфа", "Asia/Yekaterinburg"), (30, 35)),
    (Airport(12, "KHV", "Хабаровск", "Хабаровск", "Asia/Vladivostok"), (10, 14)),
    (Airport(13, "DME", "Домодедово", "Москва", "Europe/Moscow"), (110, 120)),
    (Airport(14, "VKO", "Внуково", "Москва", "Europe/Moscow"), (90, 100)),
    (Airport(15, "MRV", "Минеральные Воды", "Минеральные Воды", "Europe/Moscow"), (40, 45)),
    (Airport(16, "KUF", "Курумоч", "Самара", "Europe/Samara"), (25, 30)),
    (Airport(17, "TJM", "Рощино", "Тюмень", "Asia/Yekaterinburg"), (15, 20)),
    (Airport(18, "SGC", "Сургут", "Сургут", "Asia/Yekaterinburg"), (15, 18)),
)
AIRPORTS = tuple(airport for airport, _ in _AIRPORT_ROWS)
DAILY_DEPARTURE_RANGES = MappingProxyType({a.airport_id: span for a, span in _AIRPORT_ROWS})

AIRLINES = (
    Airline(1, "SU", "Аэрофлот"),
    Airline(2, "S7", "S7 Airlines"),
    Airline(3, "DP", "Победа"),
    Airline(4, "U6", "Уральские авиалинии"),
    Airline(5, "FV", "Россия"),
    Airline(6, "UT", "UTair"),
)


@dataclass(frozen=True, slots=True)
class Aircraft:
    kind: str
    seats: int
    max_route_minutes: int


# Парк по ID перевозчика
FLEETS = {
    1: (Aircraft("A320", 158, 430), Aircraft("B738", 158, 430), Aircraft("B77W", 402, 600)),
    2: (Aircraft("A320", 174, 430), Aircraft("A321", 198, 480), Aircraft("B738", 176, 430)),
    3: (Aircraft("B738", 189, 430),),
    4: (Aircraft("A320", 162, 430), Aircraft("A321", 220, 480)),
    5: (Aircraft("SU95", 87, 190), Aircraft("A320", 168, 430), Aircraft("B77W", 457, 600)),
    6: (Aircraft("AT76", 70, 140), Aircraft("B735", 116, 315), Aircraft("B738", 189, 430)),
}
# ID аэропорта → ID базирующихся в нём перевозчиков.
HUBS = {
    1: (1, 5),
    2: (5, 1),
    6: (4,),
    7: (2,),
    8: (2, 1),
    13: (2, 4),
    14: (3, 6),
    17: (6,),
    18: (6,),
}


@dataclass(frozen=True, slots=True)
class Route:
    departure_airport_id: int
    arrival_airport_id: int
    weight: int
    typical_minutes: int


# Каждая строка задаёт оба направления. Вес применяется среди соседей отправителя.
_LINKS = (
    ("SVO", "LED", 42, 90),
    ("SVO", "AER", 27, 225),
    ("SVO", "KZN", 10, 100),
    ("SVO", "SVX", 14, 145),
    ("SVO", "OVB", 12, 245),
    ("SVO", "MRV", 13, 195),
    ("SVO", "KGD", 12, 170),
    ("SVO", "KJA", 7, 285),
    ("SVO", "IKT", 6, 350),
    ("SVO", "VVO", 5, 505),
    ("SVO", "KHV", 4, 465),
    ("SVO", "UFA", 9, 130),
    ("SVO", "KUF", 8, 105),
    ("SVO", "TJM", 6, 165),
    ("SVO", "SGC", 4, 195),
    ("DME", "LED", 15, 95),
    ("DME", "AER", 14, 225),
    ("DME", "OVB", 12, 245),
    ("DME", "SVX", 7, 145),
    ("DME", "MRV", 6, 195),
    ("DME", "KZN", 4, 100),
    ("DME", "KGD", 6, 170),
    ("DME", "UFA", 4, 130),
    ("DME", "IKT", 3, 350),
    ("DME", "KUF", 4, 105),
    ("VKO", "LED", 13, 95),
    ("VKO", "AER", 12, 225),
    ("VKO", "MRV", 9, 195),
    ("VKO", "KGD", 7, 170),
    ("VKO", "UFA", 5, 130),
    ("VKO", "TJM", 5, 165),
    ("VKO", "SGC", 4, 195),
    ("VKO", "KZN", 5, 100),
    ("LED", "AER", 9, 260),
    ("LED", "KGD", 7, 115),
    ("LED", "SVX", 5, 175),
    ("LED", "OVB", 4, 270),
    ("LED", "KZN", 5, 130),
    ("LED", "MRV", 4, 225),
    ("LED", "UFA", 3, 150),
    ("LED", "KUF", 3, 140),
    ("LED", "KJA", 2, 305),
    ("LED", "IKT", 2, 365),
    ("LED", "VVO", 1, 525),
    ("LED", "KHV", 1, 490),
    ("AER", "SVX", 6, 205),
    ("AER", "OVB", 4, 270),
    ("AER", "KZN", 4, 190),
    ("AER", "UFA", 3, 185),
    ("AER", "KUF", 3, 170),
    ("AER", "TJM", 2, 225),
    ("MRV", "SVX", 4, 185),
    ("MRV", "OVB", 3, 250),
    ("MRV", "KZN", 3, 165),
    ("OVB", "SVX", 5, 135),
    ("OVB", "KJA", 5, 90),
    ("OVB", "IKT", 5, 145),
    ("OVB", "VVO", 4, 345),
    ("OVB", "KHV", 3, 300),
    ("OVB", "SGC", 3, 100),
    ("OVB", "TJM", 3, 110),
    ("KJA", "IKT", 4, 110),
    ("KJA", "VVO", 2, 290),
    ("KJA", "KHV", 2, 245),
    ("IKT", "VVO", 3, 225),
    ("IKT", "KHV", 3, 185),
    ("SVX", "VVO", 1, 405),
    ("SVX", "KHV", 1, 370),
    ("VVO", "KHV", 5, 85),
    ("KZN", "KGD", 2, 210),
    ("UFA", "SGC", 2, 125),
)
_AIRPORT_IDS = {airport.iata_code: airport.airport_id for airport in AIRPORTS}
ROUTES = tuple(
    Route(_AIRPORT_IDS[departure], _AIRPORT_IDS[arrival], weight, minutes)
    for first, second, weight, minutes in _LINKS
    for departure, arrival in ((first, second), (second, first))
)
