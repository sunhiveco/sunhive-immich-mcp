# Architecture

The unit of isolation is a single MCP session over stdio or authenticated loopback HTTP. Bootstrap builds a private in-memory HTTP transport and supplies the application with its library, renderer and owner policy. The explicit [stdio pilot](PILOT.md) selects a private profile. Its default transport allows only three identity routes.

| Path inside src/sunhive_immich | Responsibility | Allowed project dependencies |
|---|---|---|
| domain/photos.py and dates.py | Asset, Scope, Query, Page and safe failure | Domain only |
| ports/library.py | Asynchronous reads and rendering protocols | Domain |
| application/browse.py and discovery.py | Visibility, page lifecycle, selection and reauthorization | Domain and ports |
| adapters/immich.py and v4_search.py | v4 DTO validation, route choice, filters, cursor, media limits | Domain |
| adapters/mcp_server.py | Tool schemas, concurrency and safe output | Application and domain |
| adapters/http_server.py | Loopback listener and authentication | None |
| adapters/restricted.py | TLS trust, destination and method restrictions, key injection | Domain |
| adapters/profile.py | Strict local policy and approved asset IDs | Domain |
| adapters/credentials.py | Private key file validation, disconnected from demo | Domain |
| adapters/patch_contract.py | Field omission and clear semantics, no write transport | None |
| adapters/demo.py | Deterministic partial API fixtures | None |
| adapters/render.py | Decode, orient, resize and encode | Domain |
| bootstrap.py | Process lifetime and dependency injection | All |

The domain, ports and application use the standard library. Extend a use case through a narrow protocol. Keep v4 compatibility differences in the outbound adapter. Avoid cloning the whole client when adding a version. The Immich adapter delegates filter translation to v4_search. Cross-adapter imports are otherwise forbidden. Only the composition root wires them together.

A search returns a bounded page. Browse filters each asset and remembers its ID in display order. A sheet request resolves that page, verifies current ownership and visibility for each selection and fetches only the requested rendition. An unavailable item fails the sheet without renumbering the rest. No original fallback is permitted. A session retains up to 32 pages, each usable for five minutes. No media cache is persisted.

[Rendering](RENDERING.md) runs in a resource-limited child interpreter. The restricted integration path launches a fresh networkless container for each decode. Only the synthetic demo uses the local child interpreter directly. Future worker jobs should receive short-lived input handles and resource limits. Workers must have no Immich credentials. Mutation planning and approval belong to the application layer. A database or filesystem adapter must never become an alternative path into the Immich library.

The [editing and version specification](TECHNICAL_SPEC.md) assigns policy, approval, draft state, rendering and future persistence to these layers. Only bootstrap selects concrete providers.
