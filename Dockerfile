# Генератор данных — образ приложения.
ARG GENERATOR_BASE=python:3.12.16-slim-trixie
FROM ${GENERATOR_BASE}

WORKDIR /app
ENV PYTHONUNBUFFERED=1

# Зависимости проекта (см. pyproject.toml).
COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install --no-cache-dir .

CMD ["python", "-m", "generator"]
