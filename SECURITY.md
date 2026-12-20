# Security policy

This development build supports one synthetic stdio session per process. It has no live credentials, remote listener, write tools, arbitrary URL tool, upload paths or original downloads. Do not expose it as a shared service.

Report a vulnerability privately through the repository's Security tab if available. Otherwise request a private reporting channel from the maintainers without posting sensitive details. Use only synthetic reproductions. Never attach real images, keys, personal metadata or unredacted logs.

| Risk | Control in this build | Required before pilot |
|---|---|---|
| Cross-user access and stale handles | Owner and timeline checks, lookup before every rendition, expiring local handles | Authenticate the principal, validate exclusions and permission changes on real fixtures |
| Secret or prompt leakage | No credential loader, return minimal metadata | Redact SDK and transport errors, treat captions, OCR and filenames as untrusted content |
| Network and image abuse | Mock transport, fixed routes, no redirects, bounded response and pixel sizes | Bound decompression and execution off the event loop, isolate decoding, verify TLS and egress |
| Accidental changes | Read-only tools only | Separate credentials, plan digest, explicit approval, state recheck and partial recovery before any write release |

A local server can still pass outputs to a cloud client. Minimize transmitted content and obtain explicit consent for outbound processing. See [the pilot checklist](docs/PRODUCTION_TESTING.md).
