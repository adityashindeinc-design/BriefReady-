FROM python:3.12-slim
# the program that reads words from pictures
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr fonts-dejavu-core
WORKDIR /app
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend ./backend
COPY frontend ./frontend
CMD gunicorn backend.app:app --bind 0.0.0.0:${PORT:-10000} --workers 1 --threads 4 --timeout 240
