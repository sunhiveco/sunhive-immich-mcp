# Release evidence and recovery

This checklist gates the `v0.1.0` preview. Record the commit, fixture version, runner, result and remaining exceptions for every check. A checklist item without evidence remains open. The [compatibility matrix](COMPATIBILITY.md) defines the advertised scope.

| Gate | Evidence to collect |
|---|---|
| Combined branch | One focused `preview` Blacksmith batch on the combined candidate commit, including the disposable offline Immich smoke. Record included PRs and the run links. |
| Immich compatibility | Record disposable server and PostgreSQL versions, exact account scopes, ownership failures and original byte comparisons. Repeat on each advertised version. Today only v4.0.0 is targeted. |
| Clients | Exercise discovery, cancellation, image display, redacted errors and tool-list changes in each advertised client. Separate stdio from HTTP and hosted login claims. |
| Isolation | Confirm no production credentials, write routes or library mounts in generated profiles. Check that server-side policy still rejects direct hidden calls. Verify terminal denial and approval replay. |
| Performance | Record cold start and p50/p95 latency, worker memory, transfer bounds, busy rejection and cancellation cleanup on named hardware. |
| Recovery | Exercise the [recovery procedure](RECOVERY.md), including restored verified receipts and pending reservations after upload-before-receipt interruption. Record any outcomes that require operator reconciliation. |
| Distribution | Review locked dependencies, licenses, base image provenance and vulnerability reports. Build the wheel, source archive and container, reinstall in clean environments and compare their CLI behavior. Review public docs, privacy, support and release notes independently. |
| Publication | Obtain release authorization, align package version and lock, identify the exact commit and record artifact checksums. Publishing a GitHub release triggers full Blacksmith verification. Do not publish to run a test. |

## Preview publication handoff

1. Confirm the candidate tree matches the verified branch and record the supported configurations and open limitations. Record wheel and source archive SHA-256 values and the tested container image digest or image ID.
2. After approval, prepare the `v0.1.0` GitHub pre-release for that commit, with [release notes](RELEASE_NOTES.md), source archive, wheel and their checksum file. If distributing the Docker image through a registry, push the tested candidate with the matching version tag and record its registry digest. Document the exact registry path when it exists.
3. Check that downloads match the recorded checksums and monitor the full Blacksmith release workflows. Use the specific release commit and artifacts when diagnosing any failure.

For a regression, disable the affected client entry, revoke any exposed credential, return to the previous verified artifact and restore the matching archive copy. Never roll back an Immich library to repair a local workbench. On an uncertain remote outcome reconcile the exact affected IDs before another attempt. Report vulnerabilities through [security reporting](../SECURITY.md).
