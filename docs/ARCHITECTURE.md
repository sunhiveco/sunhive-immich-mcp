# Architecture

The unit of isolation is a single MCP session over stdio or authenticated loopback HTTP. Bootstrap builds a private in-memory HTTP transport and supplies the application with its library, renderer and owner policy. The explicit [stdio pilot](PILOT.md) selects a private profile. Its default transport allows only three identity routes.

| Path inside src/sunhive_immich | Responsibility | Allowed project dependencies |
|---|---|---|
| domain/photos.py and dates.py | Asset, Scope, Query, Page and safe failure | Domain only |
| ports/library.py | Asynchronous reads and rendering protocols | Domain |
| application/browse.py and discovery.py | Visibility, page lifecycle, selection and reauthorization | Domain and ports |
| adapters/immich.py and v4_search.py | v4 DTO validation, route choice, filters, cursor, media limits | Domain |
| adapters/mcp/schemas.py | Shared wire constraints, filter decoding and query construction | Domain |
| adapters/mcp_server.py, workbench.py and curation.py | MCP registration, scoped contexts, request mapping and redacted results | Shared MCP schemas, application and domain |
| domain/organization.py, archive.py, processing.py and limits.py | Typed edits, version invariants, recipe validation and byte limits | Domain only |
| ports/organization.py, archive.py and operations.py | Typed scene snapshots, transactional version storage and reviewed operations | Domain |
| application/organization.py, operations.py and archive.py | Plan changes, bind approvals to exact content, check state and report verified outcomes | Ports and domain |
| application/workbench.py, transfers.py and versions.py | Session selection checks, version comparisons, recipe replay, gallery export and staging | Application, ports and domain |
| adapters/organization.py and organization_store.py | Terminal review and MCP mapping, separately from conditional generated-row updates | Application, ports and domain |
| adapters/archive.py | Local directory admission | SQLite repository and domain |
| adapters/database/sqlite/ | SQL, schema migrations, transactions, sidecar checks and exception translation | Its own private schema and domain |
| adapters/http_server.py | Loopback listener and authentication | None |
| adapters/remote_http.py | Protected-resource metadata, token verification and per-principal dispatch for the opt-in remote profile | None |
| adapters/admin_http.py | Private operator sessions, request validation and redacted JSON | Application and domain |
| application/accounts.py and ports/accounts.py | Verified connection workflow, key references and revision checks | Domain and ports within their respective layers |
| adapters/database/sqlite/accounts.py and adapters/account_secrets.py | Transactional configuration and audit, owner-only key files | SQLite location and credential helpers, domain |
| adapters/restricted.py | TLS trust, destination and method restrictions, key injection | Domain |
| adapters/profile.py | Strict local policy and approved asset IDs | Domain |
| adapters/credentials.py | Private key file validation, disconnected from demo | Domain |
| adapters/patch_contract.py | Field omission and clear semantics, no write transport | None |
| adapters/demo.py | Deterministic partial API fixtures | None |
| adapters/render.py | Decode, orient, resize and encode | Domain |
| domain/writes.py, metadata.py, collections.py and transfers.py | Intent, validation and transfer receipts | Domain |
| ports/writes.py, catalog.py and transfers.py | Mutation, listing, storage and delivery contracts | Domain |
| application/writes.py, remote_transfers.py and insights.py | Bind plans, review effects and aggregate authorized results | Application, ports and domain |
| domain/client_edits.py and application/client_edits.py | Source-bound handoff tickets and validated drafts. Bind edit output to the authenticated session and recheck source access before and after validation. | Domain and ports within their respective layers |
| adapters/v4/ | Account binding, scoped HTTP, verification and mutation requests | Domain, v4 API, shared HTTP and search translation |
| adapters/catalog_tools.py, insights_tools.py and transfer_tools.py | Register operator capabilities | Shared MCP schemas and staging, application, ports and domain |
| bootstrap.py | Process lifetime and dependency injection | All |

The domain, ports and application use the standard library. Extend a use case through a narrow protocol. Keep v4 compatibility differences in the outbound adapter. Avoid cloning the whole client when adding a version. The Immich adapter delegates filter translation to v4_search. MCP handlers may use their shared schemas. The local archive selects the SQLite repository, which owns its migration module. The reviewed [writer](WRITER.md) shares staging and bounded HTTP readers. The explicit import graph in the architecture tests forbids other cross-adapter dependencies. Only the composition root wires them together.

A search returns a bounded page. Browse filters each asset and remembers its ID in display order. A sheet request resolves that page, verifies current ownership and visibility for each selection and fetches only the requested rendition. An unavailable item fails the sheet without renumbering the rest. No original fallback is permitted. A session retains up to 32 pages, each usable for five minutes. Browsing persists no media. The optional generated workbench can store reviewed versions in a separate private archive.

The remote edit profile uses stateless HTTP. Its authenticated dispatcher gives each linked OAuth subject and client pair a dedicated app with its own bounded Browse selections and reviewed edit state. Expiring sheet handles and edit tickets can survive independent HTTP calls from that pair. Every call still verifies OAuth access and Immich permissions, and each retained edit rechecks its source. Stdio and remote browsing profiles retain session-local selections.

[Rendering](RENDERING.md) runs in a resource-limited child interpreter. The restricted integration path launches a fresh networkless container for each decode. Only the synthetic demo uses the local child interpreter directly. Future worker jobs should receive short-lived input handles and resource limits. Workers must have no Immich credentials. Mutation planning and approval belong to the application layer. A database or filesystem adapter must never become an alternative path into the Immich library.

The [editing and version specification](TECHNICAL_SPEC.md) assigns policy, approval, draft state, rendering and future persistence to these layers. Only bootstrap selects concrete providers.

The opt-in remote profile requires an explicit linked identity, verified connector attachment origin and private local lineage directory. The [remote edit guide](REMOTE_EDIT.md) describes operator review and configuration. The [recovery guide](RECOVERY.md) covers interrupted writes and persisted receipts.

The [private admin console](ADMIN.md) uses the same account binding contract consumed by remote bootstrap. The React UI uses the admin API only. SQLite mutations and their configuration audit rows commit together. Files store opaque Immich keys under immutable IDs so a changed revision can fail closed without changing the key under an in-flight client. The account repository checks the active binding again at remote authorization and before reviewed writes. No database or provider client is exposed to the web application.

## Workbench contracts

Bootstrap supplies an actor, trusted reviewer, scoped callbacks and stores. The MCP adapter parses arguments and encodes results. Workbench resolves the original through Browse, rechecks the current session and replays recipes through Versions. Terminal review releases the renderer slot. The operation engine checks expiry again after the final asynchronous inspection. The SQLite repository checks the expected revision under its write lock, consults domain policy and verifies the saved bytes before commit. A failure rolls back the entire branch.

The generated scene adapter maps provider fields into immutable scenes and prepares bounded patches with before images. Only a staged change for the same actor can execute. Model arguments cannot confer approval. The isolated image worker validates the serialized recipe again with the shared domain rules before decoding. It never receives a key.

The [architecture checks](../tests/test_architecture.py) enforce static dependency direction and cycles, selected provider boundaries, database placement, tool naming, registry coverage and CI policy. They supplement behavioral checks for replay, stale revisions, unauthorized data, archive recovery and rejected inputs.

## Account reports and durable operator state

The report protocol in `ports/reports.py` defines group membership, typed private details and statistics. The v4 implementation owns response validation and reuses search translation. The application checks current selection access before releasing members. MCP registration owns optional exposure. Search and report continuations share query validation and page traversal. They maintain independent session limits. The worker uses the same bounded decoder for grids and exports.

Catalog reads, event discovery and collection mutations share a v4 directory reader. Reversible metadata uses the operation engine's existing plan invalidation, expiry, approval and undo checks. The upload journal, receipt repository and version archive share private SQLite location validation. Only database adapters own SQL. Public URL import has an isolated credential-free transport and shares host syntax validation with the Immich transport.

## Standalone issuer

`domain/oauth.py` owns the client and grant records and redirect matching.
`ports/oauth.py` defines atomic code, grant and local-user operations.
`application/oauth.py` signs users in and binds their consent to the current
account link revision and scopes. `adapters/database/sqlite/oauth.py` owns the
issuer's schema and grant transitions. `adapters/oauth_http.py` serves the OAuth
protocol and reuses the existing MCP verifier contract. `adapters/cimd.py`
resolves operator-approved client documents through the same private,
address-pinned transport used for remote image downloads. Bootstrap composes
the admin and MCP processes with these components. Both processes use the same
private user store. MCP tools use the associated Immich key and repeat the
existing per-operation authorization checks.
