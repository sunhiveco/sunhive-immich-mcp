# Verification

After `uv sync --locked`, use `uv run --frozen pytest -q tests/test_stdio.py` for a focused client/server test. It starts a child process, lists exactly the three read tools, searches demo scenes, decodes both JPEG responses and checks a rejected handle.

GitHub-hosted runners execute `ruff check src tests`, `ruff format --check src tests`, `mypy src`, `pytest -q` and a distribution build on Python 3.12 and 3.13. The suite exercises dependency direction, synthetic access revocation, pagination binding, disallowed media responses, malformed visibility and zero original requests. No production secrets are required.

Upcoming integration gate: use a disposable Immich v4.0.0 and PostgreSQL 19 stack with two synthetic users, shared and restricted albums, mixed formats and missing AI services. Verify real nextCursor behavior, separate statistics, no redirect bypass, bounded retries, and actual image display in each supported client. Remove only the disposable stack after verification.
