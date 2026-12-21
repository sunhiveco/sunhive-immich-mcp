# Security policy

This development build supports synthetic sessions over stdio or authenticated loopback HTTP. The [optional stdio pilot](docs/PILOT.md) reads a private credential. No credential is bundled. The separate [writer](docs/WRITER.md) can modify an account, publish links and transfer originals. Use it only with disposable generated media. Optional private storage persists upload bytes in plaintext and link fingerprints. Optional HTTPS import contacts explicitly allowed public hosts after terminal approval. Do not expose it as a shared service.

Report a vulnerability privately through the repository's Security tab if available. Otherwise request a private reporting channel from the maintainers without posting sensitive details. Use only synthetic reproductions. Never attach real images, keys, personal metadata or unredacted logs.

| Risk | Control in this build | Required before pilot |
|---|---|---|
| Cross-user access and stale handles | Owner and timeline checks, lookup before every rendition, expiring local handles | Verify direct asset links, identity changes and revocation across actual clients |
| Secret or prompt leakage | Synthetic bootstrap, separate private-file reader, limited output fields | Redact SDK and transport errors, treat captions, OCR and filenames as untrusted content |
| Network and image abuse | Mock transport, fixed routes, no redirects, bounded response and pixel sizes | Isolate decoder filesystem and network access, verify TLS and egress |
| Accidental changes | Writer requires explicit policy, key grants and terminal review | Separate credentials, plan digest, explicit approval, state recheck and partial recovery before any write release |

A local server can still pass outputs to a cloud client. Minimize transmitted content and obtain explicit consent for outbound processing. See [the pilot checklist](docs/PRODUCTION_TESTING.md).
