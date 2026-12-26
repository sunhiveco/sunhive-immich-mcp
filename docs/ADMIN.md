# Private SunHive administration

The React operator console creates and verifies Immich connections, links existing OAuth identities, rotates keys, disables access and displays configuration activity. Its listener binds to loopback. Use an operator SSH forward or a private HTTPS route. The public MCP listener and the identity provider remain separate. The console does not provision credentials in the identity provider or approve photo operations.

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

Run `uv run --frozen sunhive-immich-mcp --admin --config /private/sunhive/admin.toml` and open the configured origin. Use exactly that origin in the browser. If fronted by a private HTTPS proxy, set the HTTPS origin, preserve its Host header, and restrict network access to operators. The console uses an expiring session cookie and checks both the request origin and CSRF token for changes. Never put this listener on the public MCP route.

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
