# CLI Contract Review fee-benchmark app. Built from the fee-benchmark/ folder only
# (Railway service root directory = fee-benchmark). Shares nothing with the
# existing ContractReviewer app image at the repo root.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata \
    HOME=/home/app
# Local document reading only: Tesseract English data, Poppler, and LibreOffice.
# These packages are installed at build time so reading and OCR never need the network.
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-eng \
        poppler-utils \
        libreoffice-writer \
        libreoffice-calc \
        fonts-liberation \
        fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY feebench ./feebench
COPY migrations ./migrations
COPY seed ./seed
COPY manage.py wsgi.py start.sh ./
RUN chmod 755 /app/start.sh
# Starts as root ONLY so start.sh can chown the mounted storage volume; start.sh then drops to
# the unprivileged 'app' user (uid 10001) with setpriv before gunicorn runs.
EXPOSE 8080
# Migrations are NOT run automatically on start; Engineer runs `python manage.py migrate`
# (owner login) as a separate, approved step.
CMD ["/app/start.sh"]
