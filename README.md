# SunHive Immich MCP

Search a photo collection, see a numbered contact sheet, then inspect a pick by number. This independent Python MCP server is an early **synthetic demo**. No Immich account, API key, photo mount or network service is required. The optional [local stdio pilot](docs/PILOT.md) starts with identity verification only.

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

See [M9 validation](docs/M9.md) for the isolated Docker demo, client setup and authentication plan.

Synthetic stdio adds five tools to preview edits, list and compare drafts, apply a preset to several pictures and compose images. Try asking for a black-and-white version of photo 02 and compare it with the source. See the [technical specification](docs/TECHNICAL_SPEC.md) and [permission-aware discovery](docs/TOOL_REGISTRATION.md).

Nine shared read-only [tools](docs/MCP_TOOLS.md) exercise a subset of the [Immich v4.0.0 contract](https://github.com/immich-app/immich/blob/v4.0.0/open-api/immich-openapi-specs.json). Use stdio or [authenticated loopback HTTP](docs/HTTP.md). Search, count, explore relationships on a selection and compare up to four previews. Hosted CI checks the read adapter against [disposable Immich](docs/INTEGRATION.md). An experimental [local writer](docs/WRITER.md) supports reviewed changes and transfers on disposable Immich. Remote OAuth remains on the [roadmap](docs/ROADMAP.md).

- [Product requirements](docs/PRODUCT_REQUIREMENTS.md) and [feature inventory](docs/FEATURE_PARITY.md)
- [Architecture](docs/ARCHITECTURE.md) and [decision records](docs/decisions/0001-boundaries.md)
- [Security](SECURITY.md), [permissions](docs/PERMISSIONS.md) and [pilot gates](docs/PRODUCTION_TESTING.md)
- [Testing](docs/TESTING.md) and [contributing](CONTRIBUTING.md)

MIT licensed. Independent community project with no affiliation to the Immich team.
