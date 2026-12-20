# Release evidence and recovery

The development branch is an experiment. Record the commit, fixture version, runner, result and remaining exceptions for every check. A checklist item without evidence remains open.

| Gate | Evidence to collect |
|---|---|
| Combined branch | One focused Blacksmith dispatch on the combined commit. Record included PRs. Use workbench for cross-component changes. |
| Immich compatibility | Record disposable server and PostgreSQL versions, exact account scopes, ownership failures and original byte comparisons. Repeat on each advertised version. Today only v4.0.0 is targeted. |
| Clients | Exercise discovery, cancellation, image display, redacted errors and tool-list changes in each advertised client. Separate stdio from HTTP and hosted login claims. |
| Isolation | Confirm no production credentials, write routes or library mounts in generated profiles. Check that server-side policy still rejects direct hidden calls. Verify terminal denial and approval replay. |
| Performance | Record cold start and p50/p95 latency, worker memory, transfer bounds, busy rejection and cancellation cleanup on named hardware. |
| Recovery | Exercise the [archive recovery procedure](WORKBENCH.md), interrupted writes, duplicate results, changed sources and unsupported schema. Restore a previous build with its matching backup. |
| Distribution | Review locked dependencies, licenses, base image provenance and vulnerability reports. Build the wheel and container, reinstall in clean environments and compare their CLI behavior. Review public docs, privacy, support and release notes independently. |
| Publication | Obtain release authorization, align package version and lock, identify the exact commit and record artifact checksums. Publishing a GitHub release triggers full Blacksmith verification. Do not publish to run a test. |

For a regression, disable the affected client entry, revoke any exposed credential, return to the previous verified artifact and restore the matching archive copy. Never roll back an Immich library to repair a local workbench. On an uncertain remote outcome reconcile the exact affected IDs before another attempt. Report vulnerabilities through [security reporting](../SECURITY.md).
