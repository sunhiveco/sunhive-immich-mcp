# M10b change approval contract

The opt-in [generated workbench](WORKBENCH.md) wires a terminal reviewer and a conditional scene store. The same approval engine also gates local version saves and primary selection. The real Immich profiles expose read tools only. They have no write backend.

## Call sequence

1. Create one `Operations` per verified owner, session and event loop. Invalidate it on disconnect or identity change. A reconnected client needs new previews.
2. Validate and normalize action-specific arguments in trusted code. Use immutable bytes containing all options and destination identifiers. Include the exact input digest, source version and parent asset for a derived image. Never put credentials, media bytes or host paths into a plan.
3. Call `preview` with up to 25 changes for distinct targets. The backend authorizes the owner and records a revision and content digest for each target. It may supply the previous value for an album rename or favorite change. Display the affected set, consequences, irreversible steps and expiration to the user. Treat names and captions as data.
4. Pass only the plan ID to `execute`. Claiming the ID consumes it before any asynchronous work. The reviewer must obtain a fresh explicit human decision on the exact immutable plan through a trusted local surface. A plan ID, chat text or a tool argument cannot grant approval. The 120-second deadline includes review and waiting for earlier writes.
5. Recheck each target and policy before execution. The backend must check the same conditions at commit time, reject unsupported conditional writes and verify post-state before returning a distinct revision. A definite refusal uses `Refused`. Lost responses, cancellation during dispatch or unverifiable effects are uncertain. Never retry automatically.
6. Inspect `history` for the last 100 redacted results. The completed count identifies the verified prefix of the plan. An uncertain result requires reconciliation of the next item before further changes. Discard pending plans and undo records on uncertainty.
7. For fully verified reversible batches, `preview_undo` consumes the undo opportunity within five minutes. It rechecks the post-state and proposes inverse steps in reverse order. Execution requires a new approval. Never implicitly delete an exported or derived photo.

## Limits

The process retains at most 32 previews and 32 undo records per session. Expiration blocks execution. Private state remains in memory until consumed, invalidated, evicted or the process exits. This is session history only. Durable recovery, cross-process serialization, a production review interface and live endpoint-specific preconditions must be implemented and tested before enabling production writes. A client cannot rely on a process restart as evidence that a previous attempt had no effect.
