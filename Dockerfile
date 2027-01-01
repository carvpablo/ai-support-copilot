FROM ghcr.io/astral-sh/uv:python3.14-bookworm-slim

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

# 1. Instala dependências primeiro para aproveitar o cache de camadas do Docker
COPY pyproject.toml ./
RUN uv sync --no-install-project --no-dev

# 2. Copia o código da aplicação e instala o projeto
COPY README.md ./
COPY src ./src
COPY app ./app
RUN uv sync --no-dev

EXPOSE 8000

CMD ["sh", "-c", "uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
