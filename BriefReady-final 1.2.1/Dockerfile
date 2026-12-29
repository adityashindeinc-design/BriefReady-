FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend ./backend
COPY frontend ./frontend

RUN mkdir -p /data

ENV PYTHONUNBUFFERED=1
ENV PORT=8080
ENV DB_PATH=/data/briefready.db

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=4)"

CMD ["sh", "-c", "exec gunicorn backend.app:app --bind 0.0.0.0:${PORT} --workers ${WEB_CONCURRENCY:-1} --threads 8 --timeout 240 --graceful-timeout 30 --access-logfile - --access-logformat '%(m)s %(U)s %(s)s %(L)ss'"]
