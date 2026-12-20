# Verification

After `uv sync --locked`, use `uv run --frozen pytest -q tests/test_stdio.py` for a focused client/server test. It starts a child process, lists fourteen demo tools, edits a preview, compares drafts, searches demo scenes, decodes JPEG responses and checks a rejected handle.

## Batched checks

Group related PRs on one reviewed integration branch. Record the included PRs and commit. In GitHub Actions choose Run workflow on that branch and select one focus for the changed behavior. Record the result against that commit. Pushes and PR events launch no jobs. Use Blacksmith only. If the app lacks repository access, stop and correct access before retrying. Never fall back to GitHub-hosted compute.

- CI runs static checks, dependency boundaries and one Python 3.13 test group (workbench, access, operations, processing, discovery or transport).
- Disposable Immich runs one of packaged, inspector, offline or ml. Choose the least expensive check covering the affected boundary.
- Only publishing a GitHub release triggers both complete workflows. This validates the published release and does not block publication. Do not dispatch every focus to simulate a release.

On release, Blacksmith runners execute `ruff check src tests`, `ruff format --check src tests`, `mypy src`, `pytest -q` and a distribution build on Python 3.12 and 3.13. The suite exercises dependency direction, synthetic access revocation, pagination binding, disallowed media responses, malformed visibility and zero original requests. No production secrets are required.

A [separate hosted workflow](INTEGRATION.md) exercises a disposable Immich v4.0.0 and PostgreSQL 19 stack with two synthetic users, shared and restricted albums, generated JPEGs and disabled ML. Real ranking, OCR, mixed media performance and visual display in each supported client still require validation.
