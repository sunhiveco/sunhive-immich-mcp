# Architecture

The unit of isolation is a single stdio session. Bootstrap builds a private in-memory HTTP transport and supplies the application with its library, renderer and owner policy. No command-line or environment switch selects a live endpoint.

| Path inside src/sunhive_immich | Responsibility | Allowed project dependencies |
|---|---|---|
| domain/photos.py | Asset, Scope, Query, Page and safe failure | Domain only |
| ports/library.py | Asynchronous reads and rendering protocols | Domain |
| application/browse.py | Visibility, page lifecycle, selection and reauthorization | Domain and ports |
| adapters/immich.py | v4 DTO validation, route choice, filters, cursor, media limits | Domain |
| adapters/mcp_server.py | Tool schemas, concurrency and safe output | Application and domain |
| adapters/demo.py | Deterministic partial API fixtures | None |
| adapters/render.py | Decode, orient, resize and encode | Domain |
| bootstrap.py | Process lifetime and dependency injection | All |

The domain, ports and application use the standard library. Extend a use case through a narrow protocol. Keep v4 compatibility differences in the outbound adapter. Avoid cloning the whole client when adding a version. Each adapter is a leaf. Only the composition root wires them together.

A search returns a bounded page. Browse filters each asset and remembers its ID in display order. A sheet request resolves that page, verifies current ownership and visibility for each selection and fetches only the requested rendition. An unavailable item fails the sheet without renumbering the rest. No original fallback is permitted. A session retains up to 32 pages, each usable for five minutes. No media cache is persisted.

Future worker jobs should receive short-lived input handles and resource limits. Workers must have no Immich credentials. Mutation planning and approval belong to the application layer. A database or filesystem adapter must never become an alternative path into the Immich library.
