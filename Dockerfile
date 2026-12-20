# Both stages must use the same Python ABI and C library.
FROM python:3.13-alpine@sha256:2dafa4c95926379dcc636436837cce19e084c7c42cf65f141e011529febca06e AS base
RUN apk upgrade --no-cache && apk add --no-cache tzdata
WORKDIR /app

FROM base AS build
RUN python -m pip install --no-cache-dir uv==0.14.0
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable --no-python-downloads

FROM base AS runtime
# Neither package installation nor the bootstrap wheels are needed at runtime.
RUN python -m pip uninstall -y pip && rm -rf /usr/local/lib/python3.13/ensurepip
COPY --from=build /app/.venv /app/.venv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/nonexistent
USER 65532:65532
HEALTHCHECK --interval=2m --timeout=10s --retries=2 CMD ["/app/.venv/bin/python", "-I", "-m", "sunhive_immich.adapters.render", "probe"]
ENTRYPOINT ["/app/.venv/bin/sunhive-immich-mcp"]
