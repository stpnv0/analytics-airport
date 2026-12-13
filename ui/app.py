"""Статус платформы, управление генератором и просмотр данных рейсов."""

import os
import time
from typing import Any, Literal

import clickhouse_connect
import httpx
import requests
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="RealTime Analytics Platform — рейсы")
CH = {
    "host": os.getenv("CLICKHOUSE_HOST", "clickhouse"),
    "port": int(os.getenv("CLICKHOUSE_PORT", "8123")),
    "username": os.getenv("CLICKHOUSE_USER", "default"),
    "password": os.getenv("CLICKHOUSE_PASSWORD", ""),
    "database": os.getenv("CLICKHOUSE_DATABASE", "flights"),
}
SUPERSET_URL = os.getenv("SUPERSET_URL", "http://superset:8088").rstrip("/")
SUPERSET_PUBLIC_URL = os.getenv("SUPERSET_PUBLIC_URL", "http://localhost:8088").rstrip("/")
GENERATOR_CONTROL_URL = os.getenv("GENERATOR_CONTROL_URL", "http://generator:9100").rstrip("/")
POLL_SECONDS = int(os.getenv("UI_POLL_SECONDS", "3"))
DOCKER_SOCK = os.getenv("DOCKER_SOCK", "/var/run/docker.sock")
_STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
app.mount("/static", StaticFiles(directory=_STATIC_DIR), name="static")


def _client(database=True):
    return clickhouse_connect.get_client(**(CH if database else {**CH, "database": "default"}))


def _ch_query(sql, params=None):
    with _client() as client:
        return client.query(sql, parameters=params)


@app.get("/", response_class=FileResponse)
def index() -> str:
    return os.path.join(_STATIC_DIR, "index.html")


def check_clickhouse():
    start = time.perf_counter()
    try:
        with _client(database=False) as client:
            client.command("SELECT 1")
        return {"ok": True, "latency_ms": round(1000 * (time.perf_counter() - start), 1)}
    except Exception:
        return {"ok": False, "error": "ClickHouse недоступен"}


def check_superset():
    try:
        response = requests.get(f"{SUPERSET_URL}/health", timeout=3)
        return {"ok": response.ok, "http": response.status_code}
    except requests.RequestException:
        return {"ok": False, "error": "Superset недоступен"}


def check_generator():
    try:
        plans, events, last, origins = _ch_query("""
            SELECT (SELECT count() FROM flight_schedule), (SELECT count() FROM flight_events),
                   (SELECT maxOrNull(event_at) FROM flight_events WHERE event_at <= now64(6)),
                   (SELECT count() FROM airports)
        """).result_rows[0]
    except Exception:
        return {"ok": False, "error": "Данные рейсов недоступны; проверьте запуск генератора"}
    state = control_get()
    flowing = state.get("mode") in ("backfill", "realtime")
    return {
        "ok": True,
        "plans": plans,
        "events": events,
        "rows_total": plans + events,
        "airports": origins,
        "max_timestamp": last,
        "flowing": flowing,
        **state,
    }


@app.get("/api/status")
def status():
    return {
        "clickhouse": check_clickhouse(),
        "superset": check_superset(),
        "generator": check_generator(),
        "poll_seconds": POLL_SECONDS,
        "dashboard_url": f"{SUPERSET_PUBLIC_URL}/superset/dashboard/flight-operations/",
    }


def _control(path, payload=None):
    try:
        if payload is None and path == "rate":
            response = requests.get(f"{GENERATOR_CONTROL_URL}/{path}", timeout=3)
        else:
            response = requests.post(f"{GENERATOR_CONTROL_URL}/{path}", json=payload, timeout=3)
        if response.ok:
            return response.json()
        return {"error": f"Генератор: HTTP {response.status_code}"}
    except (requests.RequestException, ValueError):
        return {"error": "Генератор не отвечает"}


@app.get("/api/control")
def control_get():
    return _control("rate")


@app.post("/api/control")
def control_set(payload: dict[str, Any]):
    return _control("rate", payload)


@app.post("/api/control/stop")
def control_stop():
    return _control("stop", {})


def _docker_get(path):
    transport = httpx.HTTPTransport(uds=DOCKER_SOCK)
    with httpx.Client(transport=transport, base_url="http://docker", timeout=6) as client:
        response = client.get(path)
        response.raise_for_status()
        return response


def _demux_logs(data: bytes) -> str:
    out = []
    i = 0
    while i + 8 <= len(data):
        size = int.from_bytes(data[i + 4 : i + 8], "big")
        if data[i] in (1, 2):
            out.append(data[i + 8 : i + 8 + size].decode("utf-8", "replace"))
        i += 8 + size
    return "".join(out)


def _containers():
    services = {"generator", "rabbitmq", "consumer", "clickhouse", "superset", "jupyter"}
    return [
        c
        for c in _docker_get("/containers/json?all=1").json()
        if c.get("Labels", {}).get("com.docker.compose.service") in services
    ]


@app.get("/api/containers")
def containers():
    try:
        return {
            "containers": [
                {
                    "name": c["Names"][0].lstrip("/"),
                    "image": c["Image"],
                    "state": c["State"],
                    "status": c["Status"],
                }
                for c in _containers()
            ]
        }
    except Exception:
        return {"error": "Docker API недоступен", "containers": []}


@app.get("/api/logs")
def logs(name: str, tail: int = Query(default=300, ge=10, le=5000)):
    try:
        cid = next((c["Id"] for c in _containers() if f"/{name}" in c["Names"]), None)
        if cid is None:
            return {"error": "Контейнер не найден", "logs": ""}
        response = _docker_get(f"/containers/{cid}/logs?stdout=1&stderr=1&tail={tail}&timestamps=1")
        return {"logs": _demux_logs(response.content)}
    except Exception:
        return {"error": "Логи Docker недоступны", "logs": ""}


Table = Literal["v_flight_details", "flight_departures_hourly", "airports", "airlines"]
_TABLES = ("v_flight_details", "flight_departures_hourly", "airports", "airlines")
_MEASURES = (
    "planned_count",
    "departed_count",
    "arrived_count",
    "cancelled_count",
    "on_time_departure_count",
    "on_time_arrival_count",
    "passenger_sum",
    "completed_seat_sum",
)


@app.get("/api/tables")
def tables():
    return {"tables": [{"database": CH["database"], "table": table} for table in _TABLES]}


@app.get("/api/filter-options")
def filter_options():
    try:
        rows = _ch_query("SELECT airport_id, iata_code FROM airports ORDER BY iata_code")
        return {"airports": rows.result_rows}
    except Exception:
        return {"airports": []}


@app.get("/api/data")
def data(
    table: Table = "v_flight_details",
    limit: int = Query(default=20, ge=1, le=500),
    departure_airport_id: int | None = Query(default=None, ge=1),
    from_ts: str | None = None,
    to_ts: str | None = None,
    status: Literal["planned", "in_flight", "completed", "cancelled"] | None = None,
):
    where = []
    params = {
        "limit": limit,
        "origin": departure_airport_id,
        "lo": from_ts,
        "hi": to_ts,
        "status": status,
    }
    if table in ("v_flight_details", "flight_departures_hourly"):
        if departure_airport_id is not None:
            where.append("departure_airport_id = {origin:UInt32}")
        clock = "scheduled_departure_at" if table == "v_flight_details" else "departure_hour_utc"
        if from_ts:
            where.append(f"{clock} >= parseDateTime64BestEffort({{lo:String}}, 6, 'UTC')")
        if to_ts:
            where.append(f"{clock} < parseDateTime64BestEffort({{hi:String}}, 6, 'UTC')")
    if table == "v_flight_details" and status:
        where.append("status = {status:String}")
    restriction = " WHERE " + " AND ".join(where) if where else ""
    if table == "flight_departures_hourly":
        keys = "departure_hour_utc, departure_airport_id, arrival_airport_id, airline_id"
        sums = ", ".join(f"sum({name}) AS {name}" for name in _MEASURES)
        sql = (
            f"SELECT {keys}, {sums} FROM flight_departures_hourly{restriction} "
            f"GROUP BY {keys} ORDER BY departure_hour_utc DESC, departure_airport_id"
        )
    elif table == "v_flight_details":
        sql = (
            "SELECT flight_id, departure_iata_code, arrival_iata_code, airline_code, status, "
            "scheduled_departure_at, actual_departure_at, scheduled_arrival_at, "
            "actual_arrival_at, cancelled_at, seat_capacity, passenger_count, disruption_reason "
            f"FROM v_flight_details{restriction} ORDER BY scheduled_departure_at DESC"
        )
    else:
        sql = f"SELECT * FROM {table} ORDER BY 1"
    try:
        result = _ch_query(sql + " LIMIT {limit:UInt32}", params)
        return {
            "columns": result.column_names,
            "rows": result.result_rows,
            "row_count": len(result.result_rows),
        }
    except Exception:
        return {"error": "Не удалось прочитать данные; проверьте ClickHouse и границы периода UTC"}
