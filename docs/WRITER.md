# Reviewed Immich writes over local stdio

The writer is experimental. Use a disposable Immich v4 instance and generated media. It can change the owner's library, create publicly accessible links and trigger indexing. Keep the account away from personal assets. It cannot establish that an individual asset lacks a direct share link. The [pilot](PILOT.md) remains read-only and limited to reviewed assets. Starting the writer grants broader read access to the owner’s library, including directories when the key permits them.

## Setup

Use the pilot's private-file and TLS instructions. Create a separate mode 0600 configuration and key in a private directory. The following example uses placeholders. Substitute the expected account UUID, trusted hostname and locally inspected renderer image ID. Use the tunnel fields from the pilot in place of the host if needed.

```toml
host = "photos.example.invalid"
owner = "00000000-0000-4000-8000-000000000001"
key_file = "/private/example/writer.key"
allow_admin = false

[writer]
owned_library = true
renderer_image = "sha256:0000000000000000000000000000000000000000000000000000000000000000"
actions = ["favorite"]
```

The four required base permissions are `user.read`, `asset.read`, `asset.view` and `album.read`. For this example add `asset.update`. Use individually selected permissions. An unrestricted `all` key is refused. **Both administrators and regular users can write.** Set the top-level `allow_admin = true` for an administrator. This acknowledges the account role and grants no operations. Immich also enforces its own authorization and resource ownership rules.

```sh
sunhive-immich-mcp --check-profiles /private/example/writer.toml
sunhive-immich-mcp --profile writer --photos --config /private/example/writer.toml
```

The first command checks configuration structure offline. Connecting checks owner, grants and server capabilities. Do not combine this profile with `[photos]` or `allowed_tools`. Use a trusted local client with a foreground controlling terminal. No terminal means no approval. The HTTP demo cannot start this profile. The MCP client can see selected content and may transmit it to its provider.

## First change

1. Call `operation_actions` to see the intersection of configured actions and key permissions. Find a generated test asset via [library tools](INSIGHTS.md).
2. Call `operation_preview` with `action="favorite"`, the asset UUID as `target` and `value="true"`. Review the target and requested value. Other actions may require `asset_ids` or `related_id`.
3. Call `operation_execute` with the returned `plan_id` within two minutes. Read the request on the controlling terminal and type the displayed challenge only when every field is correct. The assistant cannot supply approval through MCP.
4. Inspect the result and `operation_status`. A plan is consumed once. If the result is uncertain, a change may already exist. Stop, inspect Immich independently and reconcile the affected IDs before reconnecting. Never retry automatically.

The server checks the session identity and key revision around calls and repeats inspection after review. A changed resource can invalidate the plan. Immich does not atomically bind these checks to a write. Avoid concurrent modifications. Partial changes can persist if subsequent work fails. Operation records are session-local. Only eligible metadata updates support reviewed undo. Crash recovery for committed changes is outstanding.

## Additional permissions

- [Metadata](METADATA.md) covers ratings, captions, dates, coordinates, archive, tags, people, stacks, jobs and trash. Enable `metadata_batch` alongside the individual edits for ordered multi-asset approval.
- [Collections](COLLECTIONS.md) covers private albums, event filing, directories and sharing. Enabling link creation requires revocation. A recipient can redistribute the link. Preserve a way to revoke it from Immich after this session ends.
- [Transfers](TRANSFERS.md) covers uploads, published previews, downloads, galleries and cleanup. Set `uploads` or `downloads` to true in the writer section and supply `directory` pointing to a dedicated private mode 0700 workspace. For byte-preserving imports, also set `originals = true`. Originals can include location and identity metadata. An optional `album` UUID selects a private upload destination. No transfer flag defaults to enabled.

## Optional controls

All sensitive read settings default to false. Review the [report permissions](INSIGHTS.md) before enabling archive, hidden, face, folder or private metadata access. The [read-only prefix profile](TOOL_REGISTRATION.md) can be used for less trusted clients.

Set `batch_limit` between 2 and 200 to cap a reviewed metadata batch. The default is 25. All steps must fit the approval lifetime. Enable `metadata_undo` to retain eligible prior values for five minutes. With `private_metadata=true`, reversible change previews can also disclose prior values to the client. Review this disclosure separately from the operator terminal.

`durable_staging=true` stores unencrypted pending files in the private transfer workspace. Configure `link_receipts` as an absolute path to a private directory for persistent revocation receipts. `import_hosts` enables a separately reviewed external JPEG fetch from named HTTPS hosts. No host is enabled by default.
