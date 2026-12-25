# Remote ChatGPT edit pilot

Use Immich v4.0.0 with generated photos, a dedicated non-admin user and a separate HTTPS test endpoint. Run the SunHive CLI from a trusted operator terminal on a host that can launch the isolated preview renderer. Verify the proxy preserves the public MCP Host header and uses certificate-verified TLS to reach the loopback listener. Keep the loopback port private and proxy only the MCP endpoint and protected resource metadata from SunHive. Serve authorization and token endpoints through the identity provider. The listener derives identity from the access token it verifies.

## Test configuration

1. Provide one generated photo and assign the test user's key the individual grants `user.read`, `album.read`, `asset.read`, `asset.view`, `asset.download` and `asset.upload`. This example leaves the upload album unset, so the saved version goes to the test user's library. Keep the writer's private workspace at mode 0700 and its key and profile files at mode 0600.
2. Register a ChatGPT OAuth client with your identity provider using authorization code with PKCE `S256`. Copy the exact callback shown by your ChatGPT app configuration. Use a fixed client ID and the token endpoint authentication method configured for that client. The pilot used a user-defined client with `client_secret_post`. Enable the OAuth scopes advertised and requested for the setup. The edit profile requires `photo.read`, `photo.edit` and `photo.publish`.
3. Configure the full HTTPS MCP URL, including `/mcp`, as the token audience. Provide a private RFC 7662 introspection endpoint that returns `active`, `iss`, `sub`, `client_id`, `aud`, `exp`, `scope` and `token_type`. SunHive authenticates to introspection using HTTP Basic with a separate client ID and secret. Store that secret in its own private file. [ChatGPT OAuth setup](https://developers.openai.com/plugins/build/auth)

Use the verified token subject and client ID in the remote profile. The following names and certificate paths are placeholders.

```toml
resource = "https://gallery-test.example.invalid/mcp"
issuer = "https://identity-test.example.invalid"
introspection_endpoint = "https://identity-test.example.invalid/introspect"
introspection_client_id = "sunhive-test-resource"
introspection_secret_file = "/private/sunhive/test-introspection.secret"
tls_cert_file = "/private/sunhive/test-cert.pem"
tls_key_file = "/private/sunhive/test-key.pem"
port = 8766

[[principals]]
subject = "test-user"
client_id = "registered-chatgpt-test-client"
profile = "/private/sunhive/disposable-writer.toml"
writer = true
```

Run `sunhive-immich-mcp --remote --config /private/sunhive/remote.toml` from a trusted operator terminal. A writer requires an interactive terminal, an explicit [writer profile](WRITER.md), individual Immich upload and readback grants, and OAuth scopes `photo.read`, `photo.edit` and `photo.publish`. The handler exposes the narrow gallery and edit tool list. A principal without `writer = true` uses the scoped read-only album profile. Separate linked OAuth subjects and clients use separate SDK applications. The remote edit profile uses stateless HTTP so the same principal can reuse its bounded selections and tickets across calls. A service restart clears pending edits and retains verified publication receipts.

Enable `uploads` and a private `directory` in the writer profile. Set `attachment_host` and `attachment_path_prefix` to the exact supported HTTPS attachment service's DNS hostname and path prefix. Require the host's short-lived query-bearing file reference. The service fetcher checks the literal origin and path, resolves globally routable addresses, pins the connection while preserving hostname verification, refuses redirects, and sends no Immich credentials. The allowed download content is limited to JPEG, PNG or WebP. There is no generic URL or local-file fallback. If the host lacks a stable approved origin or does not pass the actual native output, record the automatic handoff as unavailable.

Use the account, key and renderer setup in the [local writer guide](WRITER.md), with this narrower writer section. Substitute an inspected renderer image ID and the attachment origin qualified for the client. Leave broader writer operations disabled for the initial pilot.

```toml
[writer]
owned_library = true
renderer_image = "sha256:0000000000000000000000000000000000000000000000000000000000000000"
uploads = true
directory = "/private/sunhive/edit-workspace"
attachment_host = "files.example.invalid"
attachment_path_prefix = "/files/"
```

Add the HTTPS MCP URL as a private app in the ChatGPT workspace that permits custom MCP connections. Select OAuth and use the registered client credentials in the app settings. Complete login as the test user. Confirm that the app lists the photo selection, preview, edit and version tools before requesting an edit. If login succeeds but tools fail, check the registered redirect, token audience and scopes before examining the attachment configuration. If only file return fails, verify the client's exact approved origin and path using redacted operator diagnostics. Keep signed URLs out of reports and chats. [ChatGPT authentication reference](https://developers.openai.com/plugins/build/auth)

## Exercise the connected client

1. Have the client call `search_photos` or `asset_lookup`. Select an authorized fixture and call `edit_prepare`. Approve disclosure on the operator terminal before handing the sanitized preview to native ChatGPT editing.
2. Ask the client to pass the actual generated attachment to `edit_receive`, with its edit ticket. Select the host-provided attachment through the tool mechanism automatically. Do not paste a temporary URL or manufacture a file ID.
3. Call `edit_compare` with the selection and returned version handle. Confirm the original and AI result appear inline in the intended client.
4. Call `version_publish` with the same selection and `kind = "client"`. Review source, capture timestamp, exact output digest, output metadata disclosure and destination on the terminal. The saved output should be byte-identical to the approved file. Native client outputs may carry metadata. SunHive does not re-encode the approved result to add EXIF.
5. Call `version_source` for the derived asset from a new MCP session and compare the visible assets. Verify capture time after Immich metadata indexing and the unchanged original. The first pilot's persistent source link lives in SunHive's version receipt. Native Immich stacking is a follow-up.

Record results with the [acceptance checklist](TESTING.md#inline-edit-round-trip). Do not substitute the disposable attachment fixture for actual ChatGPT client evidence. No OpenAI API key, model API, hosted generative worker or production access is required.

## End the pilot

Remove or disconnect the app in the client and revoke OAuth access in the identity provider. Stop the SunHive listener and revoke the Immich key if it was created for the trial. Verify that the connector cannot retrieve another preview. Keep any required original links by securing the version receipt workspace and its backup. Review both the in-flight operation status and the exact affected asset IDs before reattempting an uncertain write. [Release recovery checklist](RELEASE_CHECKLIST.md)
