"""Состояние генератора и HTTP-управление в фоновом потоке."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from threading import Event, Lock, Thread
from time import monotonic
from typing import Annotated

import uvicorn
from fastapi import Body, FastAPI, Response

HEARTBEAT_TIMEOUT_SECONDS = 60.0


class GeneratorStatus:
    def __init__(self, batch_size: int, *, timer: Callable[[], float] = monotonic) -> None:
        self._lock = Lock()
        self._timer = timer
        self._last_heartbeat: float | None = None
        self._batch_size = batch_size
        self._mode = "init"
        self._current_timestamp: str | None = None
        self._progress_pct = 0.0

    @property
    def batch_size(self) -> int:
        with self._lock:
            return self._batch_size

    def set_batch_size(self, value: int) -> None:
        with self._lock:
            self._batch_size = value

    def update(self, *, mode: str, current_timestamp: datetime, progress_pct: float) -> None:
        with self._lock:
            self._mode = mode
            self._current_timestamp = str(current_timestamp)
            self._progress_pct = round(progress_pct, 1)
            self._last_heartbeat = self._timer()

    def heartbeat(self) -> None:
        """Цикл работает, но новых записей для обновления /rate пока нет."""
        with self._lock:
            self._last_heartbeat = self._timer()

    def health(self) -> str:
        with self._lock:
            if self._last_heartbeat is None:
                return "initializing"
            if self._timer() - self._last_heartbeat >= HEARTBEAT_TIMEOUT_SECONDS:
                return "stalled"
            return "ok"

    def as_dict(self) -> dict[str, object]:
        with self._lock:
            return {
                "batch_size": self._batch_size,
                "mode": self._mode,
                "current_timestamp": self._current_timestamp,
                "progress_pct": self._progress_pct,
            }


def create_control_app(status: GeneratorStatus, stop_event: Event) -> FastAPI:
    app = FastAPI(openapi_url=None)
    app.get("/rate")(status.as_dict)

    @app.get("/health")
    def health(response: Response) -> dict[str, str]:
        state = "stopping" if stop_event.is_set() else status.health()
        if state != "ok":
            response.status_code = 503
        return {"status": state}

    @app.post("/rate")
    def set_rate(batch_size: Annotated[int, Body(embed=True, ge=1)]) -> dict[str, object]:
        status.set_batch_size(batch_size)
        return status.as_dict()

    @app.post("/stop")
    def stop() -> dict[str, bool]:
        stop_event.set()
        return {"stopped": True}

    return app


@contextmanager
def control_server(
    status: GeneratorStatus,
    stop_event: Event,
    host: str,
    port: int,
) -> Iterator[None]:
    if not port:
        yield
        return

    app = create_control_app(status, stop_event)
    config = uvicorn.Config(app, host=host, port=port, log_config=None, access_log=False)
    server = uvicorn.Server(config)
    with config.bind_socket() as sock:
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, name="control-server")
        thread.start()
        try:
            yield
        finally:
            server.should_exit = True
            thread.join()
