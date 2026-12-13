"""Запуск потока рейсов в ClickHouse или просмотр одного батча без БД."""

import argparse
import logging
import signal
from threading import Event

from tenacity import RetryError

from generator.config import GeneratorSettings, RabbitMQSettings, get_settings
from generator.control import GeneratorStatus, control_server
from generator.generation.flights import FlightGenerator
from generator.models import FlightSchedule
from generator.repository.base import StorageError
from generator.service.generator import build_scenario, utc_now
from generator.service.rabbitmq import run_pipeline

logger = logging.getLogger("generator")


def install_signal_handlers(stop: Event) -> None:
    def handler(signum: int, frame: object) -> None:
        stop.set()

    signal.signal(signal.SIGINT, handler)
    signal.signal(signal.SIGTERM, handler)


def preview_batch() -> None:
    settings = GeneratorSettings()
    generator = FlightGenerator(build_scenario(settings))
    batch = generator.stream(utc_now).read_ready(settings.batch_size)
    plans = sum(isinstance(row, FlightSchedule) for row in batch)
    print(f"Пробный батч без записи в БД: планов — {plans}, событий — {len(batch) - plans}")
    if batch:
        print("Первая запись:", batch[0])


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="python -m generator", description="Генератор пассажирских рейсов для ClickHouse"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="Показать один батч без БД и RabbitMQ")
    mode.add_argument(
        "--consumer", action="store_true", help="Читать RabbitMQ и писать в ClickHouse"
    )
    args = parser.parse_args()
    if args.once:
        preview_batch()
        return 0

    settings = get_settings()
    g = settings.generator
    logging.basicConfig(
        level=getattr(logging, g.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    logging.getLogger("pika").setLevel(max(logging.WARNING, logger.getEffectiveLevel()))
    mq = RabbitMQSettings()
    role = "Consumer" if args.consumer else "Генератор"
    if not args.consumer:
        logger.info(
            "Генератор: очередь=%s, seed=%s, интенсивность=%s, размер батча=%s",
            mq.queue,
            g.seed,
            g.flight_intensity,
            g.batch_size,
        )
    stop = Event()
    install_signal_handlers(stop)
    status = GeneratorStatus(g.batch_size)
    try:
        with control_server(status, stop, g.control_host, 0 if args.consumer else g.control_port):
            run_pipeline(settings, mq, stop, status, consumer=args.consumer)
    except (ValueError, RetryError) as exc:
        reason = exc if isinstance(exc, StorageError) else exc.__cause__ or exc
        logger.error("%s остановлен: %s", role, reason)
        return 1
    logger.info("%s штатно остановлен", role)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
