# Pilot checklist

Live mode is unavailable in this build. M9 requires separate operator approval.

1. Verify hosted CI, real disposable v4 integration, user isolation, revoked access, original-download denial, image limits, capability detection, logs and client compatibility.
2. Bind one ordinary pilot identity to a read-only key stored in a secret manager outside the checkout. Start with a designated synthetic album and audit the effective permissions.
3. Confirm privacy and retention settings with the user before sending any metadata or images to a client. Test version, limited metadata and previews progressively. Stop on any unexpected access.
4. Disable the client entry, stop the MCP process, revoke its credential and invalidate session state for rollback. No Immich downtime should be necessary.
5. Treat any later write test as a separate exercise with disposable copies, a dedicated key, an approved plan and verified originals.
