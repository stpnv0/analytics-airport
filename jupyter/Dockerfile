ARG JUPYTER_BASE=quay.io/jupyter/scipy-notebook:2026-12-07
FROM ${JUPYTER_BASE}

USER root
RUN pip install --no-cache-dir "clickhouse-connect>=0.8.0"
USER jovyan
