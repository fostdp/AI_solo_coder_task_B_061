FROM python:3.12-slim AS builder

WORKDIR /build

COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim AS runtime

RUN groupadd -r appuser && useradd -r -g appuser -d /app -s /sbin/nologin appuser

COPY --from=builder /install /usr/local

WORKDIR /app

COPY config.py .
COPY health_config.yaml .
COPY influx_service.py .
COPY models.py .
COPY mqtt_gateway.py .
COPY health_evaluator.py .
COPY alarm_dispatcher.py .
COPY life_predictor.py .
COPY vibration_analyzer.py .
COPY erp_service.py .
COPY main.py .
COPY gunicorn.conf.py .
COPY static/ static/

RUN mkdir -p /app/logs && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

CMD ["gunicorn", "main:app", "-c", "gunicorn.conf.py"]
