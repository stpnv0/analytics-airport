"""Метаданные в PostgreSQL, результаты чартов в Redis; рейсы остаются в ClickHouse."""

import os

from sqlalchemy.engine import URL

SQLALCHEMY_DATABASE_URI = URL.create(
    "postgresql+psycopg2",
    username=os.environ["POSTGRES_USER"],
    password=os.environ["POSTGRES_PASSWORD"],
    host=os.environ["POSTGRES_HOST"],
    database=os.environ["POSTGRES_DB"],
).render_as_string(hide_password=False)

# Таймер повторяет запросы, но не обходит TTL истории. У live-чартов cache_timeout=-1.
DASHBOARD_AUTO_REFRESH_MODE = "fetch"

DATA_CACHE_CONFIG = {
    "CACHE_TYPE": "RedisCache",
    "CACHE_REDIS_URL": os.environ["SUPERSET_REDIS_URL"],
    "CACHE_KEY_PREFIX": "flight:chart:",
    "CACHE_DEFAULT_TIMEOUT": 60,
}
