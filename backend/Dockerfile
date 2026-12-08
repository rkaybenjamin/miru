FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Primero las dependencias, para aprovechar la caché de Docker
COPY pyproject.toml ./
COPY src ./src
RUN pip install -e ".[dev]"

COPY . .

CMD ["python", "-m", "miru", "db-check"]
