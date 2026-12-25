# Security policy

The default demo uses generated data. The [optional stdio pilot](docs/PILOT.md) reads a private credential. The [local writer](docs/WRITER.md) can change an Immich account, publish links and transfer originals when enabled. The [remote edit pilot](docs/REMOTE_EDIT.md) exposes a narrower set of tools through a separate opt-in HTTPS listener. Use a dedicated non-admin account with disposable, unshared media for preview validation.

Report a vulnerability privately through the repository's Security tab if available. Otherwise request a private reporting channel from the maintainers without posting sensitive details. Use only synthetic reproductions. Never attach real images, keys, personal metadata or unredacted logs.

| Risk | Control in this build | Operator check |
|---|---|---|
| Cross-user access and stale handles | Remote access maps the verified OAuth subject and client to a dedicated application. Selections expire and photo access is rechecked. | Verify consent, expiry, revocation and owner isolation for the configured clients. |
| Secrets and untrusted content | Immich API keys and introspection secrets stay in private files. Tool errors redact sensitive details. | Protect secret files and logs. Treat captions, OCR and filenames as untrusted input. |
| Network and image abuse | Attachments use one configured HTTPS host and path prefix, public DNS answers, certificate verification, and byte and pixel bounds. Redirects are refused. | Keep the decoder isolated and verify the attachment origin for the intended client. |
| Accidental changes | Disclosure and publication require separate terminal reviews. Publication checks the approved digest and source state. | Confirm the exact source and destination. Reconcile uncertain writes before retrying. |

An MCP client can transmit supplied imagery to its provider. Review the disclosure before sending a preview. Native edit outputs can carry metadata, and approved publication preserves their bytes. Optional durable staging can persist upload bytes in plaintext. Protect the private workspace and its backups. [Pilot checklist](docs/PRODUCTION_TESTING.md)

## Preview dependency review

The runtime audit flagged Pillow 13.0.0 for an ImageMath issue. SunHive's image paths only decode JPEG, PNG and WebP, reject TIFF, and do not invoke ImageMath. The fixed Pillow version was not yet available on PyPI at preview review. Recheck availability before publication and prefer the patched package when it can be installed and verified. [Pillow advisory](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9)
