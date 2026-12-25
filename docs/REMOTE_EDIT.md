# Remote ChatGPT edit pilot

Use disposable Immich data and a separate HTTPS test endpoint. Keep the existing stdio profiles and synthetic HTTP listener unchanged. The remote listener is opt-in. It binds HTTPS to loopback and expects a separately authorized test proxy to preserve the configured Host and TLS to the upstream. It ignores forwarded identity and scheme headers.

## Test configuration

Use an existing OAuth server that supports the client's authorization-code flow and RFC 7662 access-token introspection. Configure the exact HTTPS MCP resource as audience and register the intended client. Return `active`, `iss`, `sub`, `client_id`, `aud`, `exp`, `scope` and `token_type` in introspection results. The listener authenticates to introspection with client-secret basic authentication. Set the profile and secret files to owner-only access.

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

## Exercise the connected client

1. Have the client call `search_photos` or `asset_lookup`. Select an authorized fixture and call `edit_prepare`. Approve disclosure on the operator terminal before handing the sanitized preview to native ChatGPT editing.
2. Ask the client to pass the actual generated attachment to `edit_receive`, with its edit ticket. Select the host-provided attachment through the tool mechanism automatically. Do not paste a temporary URL or manufacture a file ID.
3. Call `edit_compare` with the selection and returned version handle. Confirm the original and AI result appear inline in the intended client.
4. Call `version_publish` with the same selection and `kind = "client"`. Review source, capture timestamp, exact output digest, output metadata disclosure and destination on the terminal. The saved output should be byte-identical to the approved file. Native client outputs may carry metadata. SunHive does not re-encode the approved result to add EXIF.
5. Call `version_source` for the derived asset from a new MCP session and compare the visible assets. Verify capture time after Immich metadata indexing and the unchanged original. The first pilot's persistent source link lives in SunHive's version receipt. Native Immich stacking is a follow-up.

Record results with the [acceptance checklist](TESTING.md#inline-edit-round-trip). Do not substitute the disposable attachment fixture for actual ChatGPT client evidence. No OpenAI API key, model API, hosted generative worker or production access is required.
