# Quality app image: Django (gunicorn) + remote MCP (uvicorn) share it; the command picks which one runs.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# WeasyPrint (PDF reports) needs Pango; Arabic fonts for the reports
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 fonts-noto-core fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt /tmp/req/app.txt
COPY mcp_server/requirements.txt /tmp/req/mcp.txt
RUN pip install -r /tmp/req/app.txt -r /tmp/req/mcp.txt

COPY . /app
RUN useradd --uid 1000 --create-home app \
 && mkdir -p /data/media \
 && chown -R app:app /data \
 && chmod +x /app/deploy/docker-entrypoint.sh
USER app

ENV DJANGO_MEDIA_ROOT=/data/media \
    DJANGO_DB_ENGINE=postgresql \
    DJANGO_MEDIA_ACCEL_PREFIX=/_protected_media/ \
    APP_BIND=0.0.0.0:8000 \
    APP_FORWARDED_ALLOW_IPS=*

EXPOSE 8000 8001
ENTRYPOINT ["/app/deploy/docker-entrypoint.sh"]
CMD ["web"]
