FROM python:3.12-slim

WORKDIR /app

# Install curl and system tools
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install Astral uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Copy dependencies specifications
COPY pyproject.toml .

# Install dependencies into system environment or uv venv
RUN uv pip install --system -r <(uv pip compile pyproject.toml) || uv pip install --system -e .

# Copy application source
COPY . /app

EXPOSE 8001

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
