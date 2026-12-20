# Verification

After `uv sync --locked`, use `uv run --frozen pytest -q tests/test_stdio.py` for a focused client/server test. It starts a child process, lists the nine read tools, searches demo scenes, decodes JPEG responses and checks a rejected handle.

GitHub-hosted runners execute `ruff check src tests`, `ruff format --check src tests`, `mypy src`, `pytest -q` and a distribution build on Python 3.12 and 3.13. The suite exercises dependency direction, synthetic access revocation, pagination binding, disallowed media responses, malformed visibility and zero original requests. No production secrets are required.

A [separate hosted workflow](INTEGRATION.md) exercises a disposable Immich v4.0.0 and PostgreSQL 19 stack with two synthetic users, shared and restricted albums, generated JPEGs and disabled ML. Real ranking, OCR, mixed media performance and visual display in each supported client still require validation.
