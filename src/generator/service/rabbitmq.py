"""Одна очередь RabbitMQ: подтверждённая публикация и один писатель в ClickHouse."""

import logging
from pathlib import Path
from threading import Event

import pika
from pika.adapters.blocking_connection import BlockingChannel
from tenacity import Retrying, retry_if_exception_type

from generator.config import RabbitMQSettings, Settings
from generator.control import GeneratorStatus
from generator.repository.base import Repository, StorageError
from generator.repository.clickhouse import ClickHouseRepository
from generator.service.generator import FlightBatch, GeneratorService, build_retry

logger = logging.getLogger(__name__)


def publish(channel: BlockingChannel, queue: str, batch: FlightBatch) -> None:
    channel.basic_publish(
        exchange="",
        routing_key=queue,
        body=batch.model_dump_json().encode(),
        properties=pika.BasicProperties(
            content_type="application/json", delivery_mode=pika.DeliveryMode.Persistent
        ),
        mandatory=True,
    )


def consume(
    channel: BlockingChannel,
    queue: str,
    repository: Repository,
    retry: Retrying,
    stop: Event,
) -> None:
    def handle_message(
        ch: BlockingChannel,
        method: pika.spec.Basic.Deliver,
        _properties: pika.BasicProperties,
        body: bytes,
    ) -> None:
        if method.delivery_tag is None:
            raise StorageError("Доставка без идентификатора RabbitMQ")
        batch = FlightBatch.model_validate_json(body)
        batch.store(repository, retry)
        ch.basic_ack(delivery_tag=method.delivery_tag)
        logger.debug("Обработано планов=%d, событий=%d", len(batch.schedule), len(batch.events))

    channel.basic_qos(prefetch_count=1)
    channel.basic_consume(
        queue=queue, on_message_callback=handle_message, auto_ack=False, exclusive=True
    )
    logger.info("Ожидание батчей из %s", queue)
    heartbeat = Path("/tmp/consumer.heartbeat")
    while not stop.is_set():
        heartbeat.touch()
        channel.connection.process_data_events(time_limit=1)
        if not channel.consumer_tags:
            raise pika.exceptions.AMQPError(f"Подписка на очередь {queue} отменена")


def run_pipeline(
    settings: Settings,
    mq: RabbitMQSettings,
    stop: Event,
    status: GeneratorStatus,
    *,
    consumer: bool,
) -> None:
    repository = ClickHouseRepository(settings.clickhouse)
    retry = build_retry(settings.generator)
    params = pika.ConnectionParameters(
        host=mq.host,
        port=mq.port,
        credentials=pika.PlainCredentials(mq.user, mq.password.get_secret_value()),
        blocked_connection_timeout=30,
    )

    def session() -> None:
        if stop.is_set():
            return
        with pika.BlockingConnection(params) as connection:
            channel = connection.channel()
            channel.queue_declare(queue=mq.queue, durable=True)
            if consumer:
                consume(channel, mq.queue, repository, retry, stop)
                return

            channel.confirm_delivery()
            GeneratorService(
                settings=settings,
                repository=repository,
                retry=retry,
                stop_event=stop,
                publish=lambda batch: publish(channel, mq.queue, batch),
                wait=lambda seconds: connection.process_data_events(time_limit=min(seconds, 1.0)),
                status=status,
            ).run()

    reconnect = retry.copy(retry=retry_if_exception_type(pika.exceptions.AMQPError))
    reconnect(session)
