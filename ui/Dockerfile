# Веб-интерфейс платформы (статус + просмотр данных).
ARG GENERATOR_BASE=python:3.12.16-slim-trixie
FROM ${GENERATOR_BASE}

WORKDIR /app
ENV PYTHONUNBUFFERED=1

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py ./
COPY static ./static

EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]