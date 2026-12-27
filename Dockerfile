FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8787 \
    APP=api \
    REQUEST_LOG=""

WORKDIR /app

COPY . /app

RUN useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /app/.cache \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8787 8790

CMD ["sh", "-c", "if [ \"$APP\" = \"console\" ]; then exec python ui/console.py --host \"$HOST\" --port \"$PORT\" --no-browser; else exec python server.py --host \"$HOST\" --port \"$PORT\"; fi"]
