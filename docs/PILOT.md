# Local stdio pilot

The default command runs the generated demo. The pilot requires explicit selection and a private configuration. Prefer a dedicated non-admin account with generated, unshared content. Every account needs exactly the [four pilot permissions](PERMISSIONS.md). The API key can access that account beyond the application filter. Administrator accounts are denied by default.

## Verify identity first

Run `uv sync --locked` on a trusted development workstation. Create `~/.config/sunhive-immich-mcp/config.toml` outside the checkout. Use directories with mode 0700 and separate regular files with mode 0600 owned by the user running the client. Symlinks and hard-linked files are refused. Put only the key in the separate file. Replace the sample UUID with the account ID confirmed independently in Immich.

```toml
host = "photos.example.invalid"
owner = "00000000-0000-4000-8000-000000000001"
key_file = "/absolute/private/path/pilot.key"
```

The host is a lowercase DNS hostname. The transport fixes HTTPS port 443, verifies the certificate and hostname, limits methods and routes, ignores inherited HTTP proxies and refuses redirects. Verify any reverse proxy's backend connection separately. Alternatively, replace host with an integer `port` and an absolute `ca_file` path for the [loopback TLS tunnel](M9.md#identity-preflight).

Configure a local desktop client with the installed executable. Use its absolute path, such as the one under the checkout's .venv/bin directory.

```json
{
  "mcpServers": {
    "sunhive-immich": {
      "command": "/absolute/checkout/.venv/bin/sunhive-immich-mcp",
      "args": ["--profile", "pilot"]
    }
  }
}
```

For another private configuration append `--config` and its absolute path as separate arguments. No key belongs in the arguments, environment or conversation. Identity mode lists two tools. Both take no arguments and read only the locally configured key.

- `auth_whoami` lists current grants, key creation and update dates, and differences from the pilot permission set. It reports administrator status and whether the account matches the configured owner when user access is available. A key with extra permissions can be diagnosed without authorizing the pilot.
- `auth_verify_identity` requires a compatible v4 server, an exact permission match and an approved account and role.

Never paste a key into a tool call. The response omits names, UUIDs and credentials. The command never starts an HTTP listener. A failed check requires review of the profile and key.

## Optional administrator account

If the configured account is an administrator, add the following top-level line before any `[photos]` table in the owner-only profile and restart the stdio process.

```toml
allow_admin = true
```

Only the literal TOML boolean enables this option. Remove the line or set it to false and restart to restore the default. The server warns on stderr when opt-in is enabled. The identity result reports the account's actual administrator status. Opt-in permits an administrator with the configured UUID. It never changes the account's role or grants permissions.

Keep exactly the four read permissions. Adding upload, original download or any other permission fails verification. The identity-only transport still refuses media routes. Photo mode still requires the separate flag, a private album and individually approved assets. Anyone with the raw key could use its permissions outside these application limits.

## Optional approved photo trial

Only after separate approval, add a photos table with a single private album, one to 100 approved asset IDs and the immutable ID of the reviewed local Docker image. Enter any excluded albums as UUIDs. Verify no direct asset links exist. The pilot cannot detect a newly created direct link on an approved item. Use generated material only. Review the desktop application's cloud processing and retention before enabling this step.

```toml
[photos]
album = "00000000-0000-4000-8000-000000000002"
approved = ["00000000-0000-4000-8000-000000000003"]
excluded_albums = []
renderer_image = "sha256:REPLACE_WITH_64_LOWERCASE_HEX_DIGITS"
```

Build the [demo image](M9.md) and obtain its ID with `docker image inspect sunhive-immich-mcp:demo --format '{{.Id}}'`. The approved renderer currently requires Linux with /usr/bin/docker and a trusted local Docker daemon. Run it on a dedicated workstation or disposable runner. Never grant Docker access to a public server. The worker has no mounts or networking.

Append `--photos` to the client arguments and restart to enable the nine read tools. Both the flag and valid policy are necessary. Identity is checked on startup and before and after tool execution. To disconnect, stop the process, remove the entry and revoke the pilot key. Restarting clears all selection handles.

## Multiple installations

Keep one private TOML and one key per installation. Use separate client entries, each launching its own stdio process with its own absolute `--config` and explicit `--profile`. Never let tool arguments choose a host, account or credential. Use `sunhive-immich-mcp --check-profiles /absolute/first.toml /absolute/second.toml` to review up to 16 profiles offline. This checks configuration structure, endpoint syntax, repeated endpoint and owner pairs, repeated key paths and photo policy. Output contains no host, owner, path or key. It does not open referenced keys, contact servers, verify TLS or prove access.
