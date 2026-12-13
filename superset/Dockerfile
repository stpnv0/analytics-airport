# Superset, драйвер метабазы PostgreSQL и диалект источника ClickHouse.
ARG SUPERSET_BASE_IMAGE=apache/superset:6.1.0
FROM ${SUPERSET_BASE_IMAGE}
USER root
RUN uv pip install --python /app/.venv/bin/python \
    "clickhouse-connect>=0.8.0" "psycopg2-binary>=2.9,<3" cachetools rich
ENV SUPERSET_LOAD_EXAMPLES=no TZ=UTC SUPERSET_CONFIG_PATH=/app/superset_config.py
COPY --chown=superset:superset superset_config.py /app/superset_config.py
COPY --chown=superset:superset --chmod=755 entrypoint.sh /app/superset-entrypoint.sh
COPY --chown=superset:superset provision_dashboard.py /app/
COPY --chown=superset:superset dashboard/ /app/dashboard/
USER superset
EXPOSE 8088
CMD ["/app/superset-entrypoint.sh"]
