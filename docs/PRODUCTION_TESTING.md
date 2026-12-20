# Pilot checklist

The [pilot CLI](PILOT.md) requires explicit opt-in. The [identity preflight](M9.md#identity-preflight) requires separate operator approval, as does any later photo access.

1. Verify hosted CI, real disposable v4 integration, user isolation, revoked access, original-download denial, image limits, capability detection, logs and client compatibility.
2. Bind one pilot identity to a read-only key stored in a secret manager outside the checkout. Prefer a dedicated non-admin account holding only generated test data in one private album. Administrator accounts require [explicit profile opt-in](PILOT.md#optional-administrator-account). Confirm the [exact four permissions](PERMISSIONS.md), owner and album IDs. Exclude direct share links. The application scope is narrower than the key. Never use an all-access key.
3. Verify decoder OS isolation and outbound network policy, then confirm privacy and retention settings with the user before sending any metadata or images to a client. Test version, limited metadata and previews progressively. Stop on any unexpected access.
4. Disable the client entry, stop the MCP process, revoke its credential and invalidate session state for rollback. No Immich downtime should be necessary.
5. Treat any later write test as a separate exercise with disposable copies, a dedicated key, an approved plan and verified originals.
