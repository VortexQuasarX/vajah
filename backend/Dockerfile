FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    LOCAL_SECRETS_DIR=/data \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /uvx /bin/

# Install exactly what uv.lock pins (production deps only). Cached until the lockfile changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Application source (secrets/state are excluded by .dockerignore)
COPY app ./app

# Non-root user. It owns /data (mount a volume there to keep the database, audio and generated keys) and /app.
ARG INSTALL_OPENVA=false
RUN if [ "$INSTALL_OPENVA" = "true" ]; then \
      apt-get update && apt-get install -y --no-install-recommends r-base-core \
      && Rscript -e "install.packages(c('InterVA5', 'openVA'), repos='https://cloud.r-project.org')" \
      && rm -rf /var/lib/apt/lists/*; \
    fi \
    && useradd --system --uid 10001 --home-dir /app vajah \
    && mkdir -p /app/encrypted_audio /data \
    && chown -R vajah:vajah /app /data
USER vajah

EXPOSE 8001

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8001/api/health', timeout=4).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
