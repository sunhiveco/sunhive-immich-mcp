# Private SunHive administration

The React operator console creates and verifies Immich connections, links existing OAuth identities, rotates keys, disables access and displays configuration activity. Its listener binds to loopback. Use an operator SSH forward or the authenticated HTTPS web route. The public MCP listener and the identity provider remain separate. The console does not provision credentials in the identity provider or approve photo operations.

## Build and run

Use Node 22.16 or newer and run `npm ci` followed by `npm run build` in `web/admin`. Run the Python service with its committed lock. Use separate owner-only directories for account configuration and version receipts. The account directory and the managed workspace must already exist with mode `0700`. The operator credential and private TOML files require mode `0600` in an owner-only directory. Generate a separate random operator password of at least 24 characters in a private file. The React build contains no settings or keys.

Example private admin configuration using disposable hostnames and placeholder paths.

```toml
accounts_directory = "/private/sunhive/accounts"
issuer = "https://id.example.invalid/realms/disposable"
password_file = "/private/sunhive/console.secret"
web_directory = "/path/to/sunhive-immich-mcp/web/admin/dist"
allowed_hosts = ["photos.example.invalid"]
origin = "http://127.0.0.1:8767"
port = 8767
```

Run `uv run --frozen sunhive-immich-mcp --admin --config /private/sunhive/admin.toml` and open the configured origin. Use exactly that origin in the browser. If fronted by a private HTTPS proxy, set the HTTPS origin, preserve its Host header, and restrict network access to operators. The console uses an expiring session cookie and checks both the request origin and CSRF token for changes. See HTTPS browser sign-in for the separate admin path on a shared hostname.

## Link a user

1. Create an individually scoped Immich key under the intended non-admin account. In **Connections**, enter its allowed HTTPS host and key, test the connection, verify the owner UUID and permissions, and save. The owner is checked again before saving and before accepting a rotated key.
2. Create or select an identity in the existing issuer. Use its verified `sub` claim and the configured OAuth client ID in **MCP users**. Select one or more groups. The account store is tied to its issuer and each active connection is linked to one principal. Use separate Immich keys and connections for different people.
3. Add the following section to the private remote profile. Use the same issuer as the admin settings. The remote process verifies those settings against the account database and uses a dedicated version workspace for each connection. The example digest is a placeholder for a locally inspected worker image.

```toml
[managed]
admin_config = "/private/sunhive/admin.toml"
workspace = "/private/sunhive/version-workspaces"
renderer_image = "sha256:0000000000000000000000000000000000000000000000000000000000000000"
attachment_host = "files.example.invalid"
attachment_path_prefix = "/files/"
```

4. Start or restart the remote listener from its trusted operator terminal after adding a link or rotating a key. A loaded profile is tied to its connection and link revisions. Disabling or rotating either binding blocks subsequent requests and triggers a pre-dispatch check on pending writes. In-flight requests already sent to Immich need normal reconciliation. Static profiles can coexist with managed profiles if identities and account destinations are distinct. Keep the combined listener within eight active principals.

Neither the operator login nor the Immich API key is entered in the MCP client. Link only identities from the configured issuer, and verify the available tools from the connected client's discovery before enabling writes.

## Remote capabilities

| Group | Additional OAuth grant | Scope |
|---|---|---|
| Edit and save | `photo.edit` and `photo.publish` | Native edit disclosure, file return, comparison and linked version publication. Requires the exact configured attachment origin and individually granted Immich upload/readback. |
| Albums | `photo.manage` | Private album list and detail, reviewed create, rename and update, member add/remove and album deletion. |
| Assets | `photo.manage` | Asset previews, archive and unarchive, soft trash and restore, stack and unstack where supported. |
| Metadata | `photo.manage` | Captions, favorites, ratings, capture times, time zones, locations and assigning or removing existing tags. |

`photo.read` is the MCP baseline. The connection needs the four base Immich key grants from the [writer setup](WRITER.md). Each action also needs its [album](COLLECTIONS.md) or [metadata](METADATA.md) grants. Use `operation_actions`, `operation_preview` and `operation_execute` for reviewed writes. Browser configuration does not confer operation approval. Account connections browse the permitted owner's timeline. Keep test accounts separate from personal data while qualifying a configuration.

## Backup and rotation

Stop both SunHive processes for a consistent backup of the private SQLite account database and key directory. Protect version workspaces and their receipts separately. A retired key is not used by a loaded binding. Revoke it in Immich once the replacement works and retain or retire its old file according to the backup plan. The activity panel shows configuration changes. For an interrupted request, check the resulting state before retrying. [Recovery guide](RECOVERY.md)

## Local sign-in and CIMD

To run the standalone issuer, set `local_users = true` in the private admin
configuration. Use the public HTTPS origin as `issuer`, with no path or trailing
slash. Create a user in **MCP users**, verify their Immich key in **Connections**,
then link the local user to that connection for each exact OAuth client ID.
The same user can link ChatGPT and Claude to the same Immich account. Another
user cannot link to that connection. Empty optional capabilities allow browsing
only. Disabling a user or link takes effect on the next request. Restart the
MCP listener to load newly enabled links or rotated Immich keys.

A standalone remote profile uses the same issuer and the existing `[managed]`
configuration. It has no introspection settings. For example, with illustrative
local paths and an example HTTPS origin:

```toml
resource = "https://mcp.example.test/mcp"
issuer = "https://mcp.example.test"
tls_cert_file = "/private/tls/certificate.pem"
tls_key_file = "/private/tls/key.pem"

[standalone]
cimd_clients = [
  "https://chatgpt.com/oauth/client.json",
  "https://claude.ai/oauth/mcp-oauth-client-metadata",
]

[standalone.public_clients]
example-client = ["https://assistant.example.test/oauth/callback"]

[managed]
admin_config = "/private/admin.toml"
workspace = "/private/workspace"
renderer_image = "sha256:REPLACE_WITH_APPROVED_RENDERER_DIGEST"
```

Route the issuer discovery URL, `/oauth/authorize`, `/oauth/token` and
`/oauth/revoke` to the same HTTPS listener as `/mcp`. The admin console retains
its private listener. The managed listener still requires an operator terminal
for reviewed writes. Configure each trusted client's exact metadata URL under
`cimd_clients`, restart the listener and choose CIMD in the client. Confirm that
the client advertises public OAuth with PKCE S256 and sends the canonical MCP
resource. Use the [ChatGPT authentication guide](https://developers.openai.com/plugins/build/auth)
or [Claude connector authentication guide](https://claude.com/docs/connectors/building/authentication)
to identify the current client and callback. Registered native callbacks on
loopback can vary the port. The hostname, path and query must match the document.
Other browser callbacks match the registered URL exactly.

The authorization database lives alongside the account database. Grant and
token records belong to one issuer. For an isolated trial or a migration to a
new issuer, use a new private account directory and create fresh links. Keep
the previous deployment and store available until client reconnection is verified.

## HTTPS browser sign-in

To open the operator console over the same HTTPS hostname as MCP, set the
admin process's `origin` to the exact public HTTPS origin and set
`path_prefix = "/admin"`. Keep the admin listener bound to loopback and
route only `/admin` and `/admin/` with its subpaths to that listener.
Preserve the original path and the configured Host through the proxy. Leave
the MCP and OAuth routes pointed at the MCP listener. Set an ingress body
limit for the admin route and keep credentials out of access logs.

Open `https://mcp.example.test/admin/` and use the separate operator
password. The console uses a browser session whose secure cookie applies
only under `/admin/`. Mutating requests require the configured HTTPS origin
and a session-bound CSRF token. The operator can create and disable MCP users,
link Immich accounts and rotate their keys. MCP user credentials are for
connector consent and do not grant operator access.
