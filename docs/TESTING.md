# Verification

After `uv sync --locked`, use `uv run --frozen pytest -q tests/test_stdio.py` for a focused client/server test. It starts a child process, lists fourteen demo tools, edits a preview, compares drafts, searches demo scenes, decodes JPEG responses and checks a rejected handle.

## Batched checks

Group related PRs on one reviewed integration branch. Record the included PRs and commit. In GitHub Actions choose Run workflow on that branch and select one focus for the changed behavior. Record the result against that commit. Development pushes and PR events launch no jobs. When manual dispatch is unavailable, a maintainer can explicitly create a dedicated branch named `checks/workbench/<batch>` at the reviewed commit. Only that branch pattern selects the focused workbench check on push. Do not develop on a check branch or create one for each PR. Use Blacksmith only. If the app lacks repository access, stop and correct access before retrying. Never fall back to GitHub-hosted compute.

- The workbench focus also builds the runtime image, exercises its installed stdio entry point and scans it for high and critical vulnerabilities and secrets with a checksum-verified Trivy binary. CI runs static checks, dependency boundaries and one Python 3.13 test group (workbench, access, operations, processing, discovery or transport).
- The `preview` focus verifies OAuth, attachments, reviewed publication, recovery and stdio. It also clean-installs and exercises the release wheel, verifies and scans the non-root image, and records archive checksums. Create one `checks/workbench/preview-<batch>` ref at the final candidate to include the disposable offline Immich smoke in the same batch. Neither workflow publishes artifacts to a public registry.
- The `admin` focus checks private configuration, OAuth scope and link revocation, reviewed writer operations, and the React build. A `checks/workbench/admin-<batch>` ref selects both this check and the disposable offline Immich smoke. The smoke verifies the remote action policy using generated album, asset and metadata operations.
- Disposable Immich runs one of packaged, inspector, offline or ml. Choose the least expensive check covering the affected boundary.
- Only publishing a GitHub release triggers both complete workflows. This validates the published release and does not block publication. Do not dispatch every focus to simulate a release.

On release, Blacksmith runners execute `ruff check src tests`, `ruff format --check src tests`, `mypy src`, `pytest -q` and a distribution build on Python 3.12 and 3.13. The suite exercises dependency direction, synthetic access revocation, pagination binding, disallowed media responses, malformed visibility and zero original requests. No production secrets are required.

A [separate hosted workflow](INTEGRATION.md) exercises a disposable Immich v4.0.0 and PostgreSQL 19 stack with two synthetic users, shared and restricted albums, generated JPEGs and disabled ML. Real ranking, OCR, mixed media performance and visual display in each supported client still require validation.

## Inline edit round trip

Use two owners and a generated fixture in a disposable library. Seed one visible photo with a fixed capture time and explicit offset, another with a different capture time and an unauthorized photo owned by the second owner. Record the visible source bytes, capture time, original asset ID and current native edits. Use only the generated fixture in ChatGPT. Keep the test account's scopes narrower than its available Immich permissions so authorization is exercised independently.

| Gate | Pass evidence |
|---|---|
| Connect | An authenticated ChatGPT session can search the permitted fixture. Wrong owner, audience or client, revoked access and direct addressing of the unauthorized photo fail. |
| Prepare | The chosen source matches the numbered selection. The authorized preview contains no GPS, private EXIF or embedded preview. A stale handle cannot disclose pixels. |
| Edit and return | A native ChatGPT edit based on that preview reaches the pending SunHive session as an actual file without a picker. Record host, fixture, output digest, dimensions and observed handoff mode. A simulated attach, an externally supplied file and direct Immich access are separate evidence. |
| Compare and approve | Inline view labels original and draft. Approval binds source, capture time, digest, optional stack and destination. A different output, changed source or expired review cannot write. |
| Save and verify | `version_publish` produces a distinct asset. Readback matches approved bytes and the source capture instant, including a fixture whose local date differs from UTC. Lineage links the saved asset to the original after reconnect. The original bytes and native edits remain unchanged. If requested, the native stack has exactly the intended members and the original remains primary. |
| Recover and show | Simulate disconnect after upload, duplicate and failed association. Reconcile state without repeating uncertain writes. The inline gallery labels a result as saved only after verification and exposes both permitted assets. |

Record the revision and which gates ran, including any blocked client handoff. Keep production photos, identifiers and credentials out of fixtures and CI. Select the `inline-edit` focus during development or `preview` for release preparation. Run actual client-native visual acceptance separately from hosted automated checks, which use a generated attachment and a disposable Immich server.
