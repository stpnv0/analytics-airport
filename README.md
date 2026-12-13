# Потоковая аналитика пассажирских рейсов

Платформа моделирует рейсы 6 авиакомпаний между 18 аэропортами. На синтетических данных можно отслеживать вылеты, прилёты и отмены, сравнивать причины задержек и находить часы пик.

## Архитектура

```mermaid
flowchart LR
    G[Генератор на Python] --> Q[RabbitMQ] --> C[Consumer] --> DB[ClickHouse]
    DB --> S[Apache Superset]
    DB --> J[JupyterLab]
    DB --> U[Веб-интерфейс]
    S --- P[PostgreSQL]
    S --- R[Redis]
```

Генератор публикует расписание и события рейсов. Consumer записывает их в ClickHouse, где два материализованных представления обновляют почасовую статистику.

## Запуск

Нужен Docker с Docker Compose. В корне проекта создайте `.env` из [`.env.example`](.env.example):

```sh
test -f .env || cp .env.example .env
```

Заполните все пустые значения в `.env`: `CLICKHOUSE_PASSWORD`, `RABBITMQ_PASSWORD`, `SUPERSET_POSTGRES_PASSWORD`, `SUPERSET_ADMIN_PASSWORD`, `SUPERSET_SECRET_KEY` и `JUPYTER_TOKEN`. Для каждого можно сгенерировать отдельное значение командой `openssl rand -hex 32`.

Для первого запуска задайте `GENERATOR_BACKFILL_START` на 10 дней раньше текущей даты в формате `YYYY-MM-DDT00:00:00Z`.

```sh
docker compose up -d --build --wait
```

Схема ClickHouse и дашборд Superset создаются автоматически. Пока загружается история, графики могут быть неполными. Для остановки с сохранением данных выполните `docker compose down`.

## Сервисы и доступ

В таблице указаны стандартные логины. Пароли и токен задаются в `.env`. Стенд предназначен для локального запуска.

| Сервис | Адрес | Вход |
|---|---|---|
| Superset | [localhost:8088](http://localhost:8088/superset/dashboard/flight-operations/) | `admin` / `SUPERSET_ADMIN_PASSWORD` |
| JupyterLab | [localhost:8888](http://localhost:8888/lab/tree/work/demo_flights.ipynb) | Токен `JUPYTER_TOKEN` |
| RabbitMQ | [localhost:15672](http://localhost:15672), `5672` (AMQP) | `flights` / `RABBITMQ_PASSWORD` |
| ClickHouse | `localhost:8123` (HTTP), `localhost:9000` (TCP) | `default` / `CLICKHOUSE_PASSWORD` |
| Веб-интерфейс | [localhost:8000](http://localhost:8000) | Без авторизации |
| Генератор | [localhost:9100/health](http://localhost:9100/health) | Без авторизации |
| PostgreSQL | `postgres:5432` (внутри Compose) | `superset` / `SUPERSET_POSTGRES_PASSWORD` |
| Redis | `redis:6379` (внутри Compose) | Без пароля |

### Очередь RabbitMQ

В панели RabbitMQ откройте **Queues and Streams → flights.queue**. `Ready` — батчи, ожидающие обработки, `Unacked` — полученные, но ещё не подтверждённые.

## Superset

На дашборде три вкладки: «Сейчас», «Итоги» и «Задержки». Вкладка «Сейчас» обновляется каждые 10 секунд.

![Текущая ситуация по аэропортам](docs/screenshots/superset-overview.png)

<details>
<summary>Итоги и задержки</summary>

![Итоги по аэропорту SVO](docs/screenshots/superset-airport.png)
![Причины задержек и распределение по часам](docs/screenshots/superset-delays.png)

</details>

## Jupyter

Откройте [demo_flights.ipynb](notebooks/demo_flights.ipynb) в JupyterLab и выберите **Restart Kernel and Run All Cells**. Ноутбук сравнивает долю задержек по аэропортам, определяет часы пик и выявляет задержки от 90 минут.

![Количество вылетов и доля задержек от 15 минут по аэропортам](docs/screenshots/jupyter-airports.png)

![Взлёты, посадки и прибывающие пассажиры по часам](docs/screenshots/jupyter-flow.png)

![Причины задержек и потери времени пассажиров](docs/screenshots/jupyter-causes.png)
