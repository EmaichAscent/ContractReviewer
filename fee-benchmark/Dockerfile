# CLI Contract Review fee-benchmark app. Built from the fee-benchmark/ folder only
# (Railway service root directory = fee-benchmark). Shares nothing with the
# existing ContractReviewer app image at the repo root.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY feebench ./feebench
COPY migrations ./migrations
COPY manage.py wsgi.py ./
USER app
EXPOSE 8080
# Migrations are NOT run automatically on start; Engineer runs `python manage.py migrate`
# (owner login) as a separate, approved step.
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:-8080} --workers 2 --threads 4 --timeout 120 --forwarded-allow-ips='*' wsgi:app"]
