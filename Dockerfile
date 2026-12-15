FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Runtime dependencies only (no torch / aider / dev tools).
COPY requirements-prod.txt .
RUN pip install --no-cache-dir -r requirements-prod.txt

COPY bara/ ./bara/
WORKDIR /app/bara

# Collect static files at build time. The secret key is a throwaway value that
# is only used for this step, never at runtime.
RUN DJANGO_SECRET_KEY=build-only-not-a-secret \
    python manage.py collectstatic --noinput

RUN useradd --system --no-create-home app
USER app

EXPOSE 8000

# gthread workers: a slow model call only blocks one thread. The timeout is
# above AGENT_MAX_STEPS x CHAT_TIMEOUT_SECONDS for typical settings.
CMD ["gunicorn", "mysite.wsgi:application", \
     "--bind", "0.0.0.0:8000", \
     "--workers", "2", \
     "--threads", "4", \
     "--timeout", "400", \
     "--access-logfile", "-"]
