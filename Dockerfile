FROM python:3.13-slim-bookworm AS build
WORKDIR /app
RUN python -m pip install --no-cache-dir uv==0.14.0
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable --no-python-downloads

FROM python:3.13-slim-bookworm
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/nonexistent
USER 65532:65532
ENTRYPOINT ["/app/.venv/bin/sunhive-immich-mcp"]
