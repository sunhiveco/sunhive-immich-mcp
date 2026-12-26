# SunHive Immich MCP

SunHive Immich MCP is a self-hosted Python MCP server for browsing photos and approving edits in Immich. Start with the generated demo, then choose an opt-in profile for your own test instance. The demo needs only a local process and an MCP client.

| Profile | Start here |
|---|---|
| Generated photos over stdio | Follow the quickstart below. |
| Scoped Immich browsing over stdio | Verify identity and configure an explicit photo scope in the [local pilot guide](docs/PILOT.md). |
| Reviewed Immich operations over stdio | Use a dedicated test account and the [terminal-reviewed writer guide](docs/WRITER.md). |
| ChatGPT native editing and reviewed save | Run the [opt-in OAuth pilot](docs/REMOTE_EDIT.md) with a separate HTTPS endpoint and a disposable Immich library. |
| Private connection and user management | Build the [admin console](docs/ADMIN.md) to link OAuth identities and enable reviewed remote album, asset and metadata tools. |

## Try the demo

Install Python 3.12 or newer and [uv](https://docs.astral.sh/uv/). From a checkout run

```sh
uv sync --locked
uv run --frozen sunhive-immich-mcp
```

The process waits for an MCP client on standard input. To use it with a client supporting stdio and images, configure a local server like this, replacing the directory with your checkout.

```json
{
  "mcpServers": {
    "sunhive-immich": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/sunhive-immich-mcp", "run", "--frozen", "sunhive-immich-mcp"]
    }
  }
}
```

Ask the client to search for **sunset**, show a contact sheet and enlarge photo **02**. The ten generated scenes use simple word matching. Other useful words include `beach`, `city`, `mountain` and `lake`. Stop the client and remove its server entry to disable the demo. No session state persists.

## Explore more with generated images

Add `--workbench` to the stdio arguments for [local version storage, transfer verification and organization](docs/WORKBENCH.md). Try a [photo book plan](docs/CURATION.md) or a before-and-after comparison. Workbench changes require local review for saving versions and changing generated records. This mode cannot connect to a real library.

## Project status

See [compatibility and limitations](docs/COMPATIBILITY.md) for the preview scope and evidence. The [isolated Docker demo](docs/M9.md) exercises the packaged stdio profile with generated media.

Synthetic stdio adds five tools to preview edits, list and compare drafts, apply a preset to several pictures and compose images. Try asking for a black-and-white version of photo 02 and compare it with the source. See the [technical specification](docs/TECHNICAL_SPEC.md) and [permission-aware discovery](docs/TOOL_REGISTRATION.md).

The Immich integration targets v4.0.0. The connected ChatGPT pilot verified selection, native image editing, automatic file return, inline comparison and a terminal-approved save through SunHive. The saved image keeps the source capture time and an original link in SunHive's receipt. The same workflow uses the client's native editor without an OpenAI API key or a file picker. The pilot used a dedicated test account with generated media. [Pilot evidence](docs/TECHNICAL_SPEC.md#proof-of-concept-and-product-scope)

- [Product requirements](docs/PRODUCT_REQUIREMENTS.md) and [feature inventory](docs/FEATURE_PARITY.md)
- [Architecture](docs/ARCHITECTURE.md) and [decision records](docs/decisions/0001-boundaries.md)
- [Security](SECURITY.md), [permissions](docs/PERMISSIONS.md) and [pilot gates](docs/PRODUCTION_TESTING.md)
- [Testing](docs/TESTING.md) and [contributing](CONTRIBUTING.md)
- [v0.1.0 preview notes](docs/RELEASE_NOTES.md) and [roadmap](docs/ROADMAP.md)

MIT licensed. Independent community project with no affiliation to the Immich team.
