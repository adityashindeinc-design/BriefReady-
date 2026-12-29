FROM python:3.12-slim
# the program that reads words from pictures
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr fonts-dejavu-core
WORKDIR /app
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend ./backend
COPY frontend ./frontend
ENV PYTHONUNBUFFERED=1
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','10000')+'/healthz',timeout=4)"
# "exec" lets the stop signal reach gunicorn, so running requests can finish.
# The access log leaves out addresses and query strings (saved-brief searches).
CMD exec gunicorn backend.app:app --bind 0.0.0.0:${PORT:-10000} --workers ${WEB_CONCURRENCY:-1} --threads 8 \
  --timeout 240 --graceful-timeout 30 --access-logfile - --access-logformat '%(m)s %(U)s %(s)s %(L)ss'
