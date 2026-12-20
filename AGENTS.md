# Working agreements

Use Python 3.12+, uv and the committed lock. Read docs/ARCHITECTURE.md before changing dependencies. Keep wire DTOs in adapters and construct dependencies only in bootstrap. Add a negative test for each new exposure path. Use generated fixtures exclusively. No real credentials, user media, production hosts, or private metadata in commits, prompts, issues or CI.

Prefer one numbered branch per issue and a draft pull request. Use one focused local test when debugging. Run full suites on hosted CI. Check failing jobs and fix root causes before review. Do not enable writes or production connections as part of read-only work.
