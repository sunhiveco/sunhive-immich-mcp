# Permission-aware tool registration plan

## M10a — Discover and explain

Preserve the synthetic demo and the explicit identity-only profile. Keep `whoami` and `verify_identity` available in the latter. Add a separate opt-in capability profile. The strict four-permission pilot remains the default for existing read installations.

Create a single typed registry in the application layer. Each entry declares its tool name, required operations, read or write effect, feature dependencies, resource limits and approval rule. A v4 adapter translates Immich permissions into those operations. The domain evaluates policy with no SDK imports. The MCP adapter uses the decision to register handlers and explain omissions.

At session start verify server version, owner UUID, account role and current key. Intersect granted operations with the local profile, implemented handlers, enabled features and permitted resources. Reject unknown scopes for authorization. Treat all-access keys as diagnostic only. An administrator opt-in never expands key scope. A diagnostic can report excess grants even when access is refused. Add a redacted explanation for each unavailable tool.

## M10b — Recheck and approve

Refresh before privileged calls and before returning data. On identity change, revocation or failed verification invalidate handles and pending approvals. Refresh the tool list with a list-changed notification where supported. Require reconnect where the client caches discovery. Always enforce the policy on invocation even for a previously listed tool name.

Expose a preview of a proposed change first. Bind a short-lived, single-use approval to owner, session, operation, exact inputs, content digest, target IDs and current state. Require a trusted human confirmation outside model-controlled arguments. Revalidate those facts immediately before execution. Record redacted results and stop on ambiguous outcomes. Never retry writes blindly. Cleanup requires independent authorization.

## M11–M13 — Implement in stages

The following are endpoint grants. The application additionally requires identity and resource checks, including read-back for writes. Operations with no implementation stay hidden.

| Operation | Immich v4 minimum relevant grants | Additional condition |
|---|---|---|
| Identify | Current key, user.read for account details | No media |
| Search and inspect | asset.read, album.read | Enforce owner, album and reviewed asset IDs |
| Thumbnail and preview | asset.view plus inspection | Isolated decoder |
| Original export | asset.download plus inspection | Explicit transfer approval, bounded private destination |
| Upload | asset.upload, asset.read | Approved input, size and type checks, duplicate check before and after |
| Create private album | album.create, album.read | Validate initial assets and verify membership |
| Rename | album.update, album.read | Verify prior name and ownership |
| Add or remove members of an existing album | albumAsset.create or albumAsset.delete respectively, album.read | Confirm exact asset IDs, preserve originals |
| Delete, share or administer | Disabled | Separate future review and explicit policy |

Build discovery and authorization tests in parallel with isolated transfer staging. After approval enforcement passes, develop album operations and transfers in parallel. Keep writes behind disabled-by-default feature flags. Never pass an Immich key to an Internet download host.

## Acceptance

Run a generated permission matrix on hosted CI, covering missing and additional grants, mismatched owners, role changes, stale sessions, replayed approvals and unsupported features. Use disposable v4 accounts to exercise creation, original byte comparison, duplicate detection, private album membership, renaming and refused writes. Verify discovery and direct calls in a real stdio client. A production pilot needs independent approval for named actions and retention. Direct API integration tests alone do not establish that a write tool is available.
