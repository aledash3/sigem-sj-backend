FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/proyecto/.venv/bin:$PATH"
WORKDIR /proyecto
RUN chown 1000:1000 /proyecto
COPY pyproject.toml uv.lock ruff.toml ./
RUN uv sync --locked --no-cache

COPY app/ app/
COPY tests/ tests/
USER 1000:1000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
