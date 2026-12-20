# Contributing

Choose a [milestone](docs/ROADMAP.md) and open an issue describing one behavior and its acceptance checks. Use a numbered feature branch such as `002-contract-tests`. Keep generated samples small and reproducible. Implement behavior independently from public interfaces. Include any needed third-party license notices.

Use `uv sync --locked`. Check formatting, types and the most relevant test using [these commands](docs/TESTING.md). Open a draft PR linking the issue with a summary of the user-visible change, permission impact and rollback. Require green hosted CI and independent review before merging. Send sensitive reports privately as described in SECURITY.md.
