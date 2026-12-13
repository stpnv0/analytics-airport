#!/usr/bin/env bash
#
# Самоинициализация Superset перед стартом сервера.
# Стандартный CMD образа (run-server.sh) просто запускает gunicorn и НЕ выполняет
# `superset init`. На чистой метабазе PostgreSQL этот скрипт создаёт
# таблицы, администратора, роли и подключение к ClickHouse.
set -euo pipefail

echo "[superset-entrypoint] db upgrade"
superset db upgrade

echo "[superset-entrypoint] ensure admin (${SUPERSET_ADMIN_USER:-admin})"
superset fab create-admin \
    --username "${SUPERSET_ADMIN_USER:-admin}" \
    --firstname Admin \
    --lastname User \
    --email "${SUPERSET_ADMIN_EMAIL:-admin@example.com}" \
    --password "${SUPERSET_ADMIN_PASSWORD:?Set SUPERSET_ADMIN_PASSWORD}" \
    >/dev/null 2>&1 || echo "[superset-entrypoint] admin уже существует"

echo "[superset-entrypoint] init (разрешения)"
superset init

echo "[superset-entrypoint] импорт YAML при первом запуске"
python /app/provision_dashboard.py

echo "[superset-entrypoint] запуск сервера"
exec /app/docker/entrypoints/run-server.sh "$@"