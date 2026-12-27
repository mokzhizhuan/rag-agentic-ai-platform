FROM python:3.12-slim AS application
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# Local text recognition for scanned pages: English, Simplified Chinese, Japanese and Korean.
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-osd tesseract-ocr-chi-sim tesseract-ocr-jpn tesseract-ocr-kor \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt constraints.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
FROM application AS cloud
RUN pip install --no-cache-dir gunicorn==23.0.0
# New private-file volumes take this owner, so the hardened stack can run without root.
RUN install -d -o 10001 -g 10001 /var/lib/rag/media
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "4", "--timeout", "180", "config.wsgi:application"]

FROM application AS development
CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py runserver 0.0.0.0:8000"]
