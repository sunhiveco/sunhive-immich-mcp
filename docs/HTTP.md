# Local Streamable HTTP demo

Use stdio by default. For a local native client that supports custom headers, generate a fresh random demo token for one trusted operator in a private terminal.

```sh
export SUNHIVE_DEMO_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
uv run --frozen sunhive-immich-mcp --http
```

Connect to `http://127.0.0.1:8765/mcp`. Provide the same environment value through the client's secret manager as a Bearer token in the Authorization header on every request. Use a dedicated demo token. Never reuse an Immich key. Do not pass secrets in URLs or client prompts.

Each initialized SDK session has its own page handles. Treat the session ID as sensitive too. All holders of this single token share one synthetic identity. This transport has no OAuth, TLS, browser access, remote access or production support. Do not proxy, port-forward or tunnel the listener.

The server rejects missing and duplicate credentials, browser origins, unexpected host headers, non-loopback peers and query strings. The SDK limits requests to 64 KiB and up to eight sessions, expiring idle sessions after five minutes. Uvicorn access logging and proxy-header trust are disabled. The adapter removes authorization before SDK dispatch and lets cancellation propagate.

Stop with Ctrl+C and run `unset SUNHIVE_DEMO_TOKEN`. Restart with a new token to rotate it and reset sessions.
