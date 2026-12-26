# Engineering roadmap

Targets describe planned releases. No release has shipped. M0 and M1 form the merged baseline. M2–M8 have a merged read-only baseline. [M9 validation](M9.md) uses disposable fixtures. The CLI defaults to generated scenes. The [local pilot](PILOT.md) defaults to identity verification.

M2–M4 include the v4 adapter, two MCP transports and a disposable integration test. M5 checks identity, visibility and album overlap. M6–M7 cover typed searches, bounded counts and sheet-level discovery. M8 provides previews, thumbnails and contact sheets.

Before live validation, check direct asset sharing, redaction and worker isolation. Disposable tests cover semantic search, OCR and graphical selection. Verify each intended desktop application separately. The writer can read queue counters only with administrator opt-in and queue.read. Private face thumbnails require explicit opt-in and person.read. Native HDR and JPEG XL processing remain outside the supported rendering path. See [pilot gates](PRODUCTION_TESTING.md).

## Current development status

The generated [workbench](WORKBENCH.md) changes generated data. The opt-in local stdio `writer` can operate across the configured owner's Immich library. It requires explicit configuration, individual API permissions and trusted terminal review for writes. The scoped read profiles remain read-only. The opt-in OAuth remote edit profile exposes only photo selection, preview, reviewed edits and version lineage for a linked account.

These entries describe code in the development tree. Acceptance requires recorded results for the release revision. The milestone lists below describe the complete target scope and gates.

| Milestones | Available in development | Remaining work or evidence |
|---|---|---|
| M5–M9 | Scoped photo browsing, read profiles and writer-only [directory](COLLECTIONS.md) and [scan](INSIGHTS.md) tools | Direct asset sharing checks, large-library behavior, desktop client and rendering evidence |
| M10 | Permission-aware reads, explicit writer actions, terminal review, expiry, state fingerprints, replay prevention, generated undo and reviewed metadata undo | Durable reconciliation after disconnect, extended remote undo and concurrent-write handling |
| M11–M12 | Draft edits, local generated archive, [metadata and stack actions](METADATA.md), private albums and membership, and durable lineage for reviewed client edits | Native reversible edits, multi-parent lineage, account-wide change review and per-action v4 validation |
| M13 | [Reviewed transfers](TRANSFERS.md), local and allowlisted imports, resumable private staging, sanitized preview uploads, approved draft publication, private original and ZIP exports, session cleanup | Full-resolution derived images, native multipart sessions and reconciliation, broader formats and handoffs |
| M14 | [Expiring links and event filing](COLLECTIONS.md), selected trash and restore, job requests, queue status and people merges | Unattended event automation, per-job completion and merge side effects |
| M15 | [SDR thumbnail evaluation and rankings](CURATION.md), event and book suggestions | Original and HDR evaluation, representative visual acceptance and false-positive analysis |
| M16–M17 | Local presets, batches, compositions and horizontal stitching. The [connected pilot](TECHNICAL_SPEC.md#proof-of-concept-and-product-scope) verified native editing, automatic file return, reviewed save and inline retrieval through SunHive MCP. | Validate additional clients and image operations, advanced geometry, full-resolution source processing and multi-source publication. |
| M18 | [62 reference tool mappings](FEATURE_PARITY.md), permissions, tests and intentional restrictions | Compare release limits and record passing evidence for every option |
| M19–M20 | [Release checklist](RELEASE_CHECKLIST.md), archive recovery and demo guide | Compatibility matrix, independent security review, client and performance measurements, authorized release |
| M21 | Book plans, proposed event labels and offline checks of separate profiles | Scheduling, interactive configuration, administrative interface and book output |

## First-release milestones

M0–M25 below retain the long-term scope. This table records the first-release boundary and the results for one OAuth-connected ChatGPT configuration using a generated fixture. **No OpenAI API integration.**

| Milestone | Pilot evidence | Remaining release checks |
|---|---|---|
| 1. Connect and browse | Passed. The real connector authenticated the non-admin account and delivered its selected preview. The edit profile now retains bounded selections across independent requests from the same OAuth account and client. | Verify revocation and client setup on each supported configuration. |
| 2. Prove automatic edit return | Passed. The host returned the exact native PNG through the file parameter, and SunHive staged it and displayed both previews. | Check file-service origin and supported file behavior when qualifying more client configurations. |
| 3. Approve, save and link | Passed. Terminal review authorized one distinct asset. Saved bytes and capture time were verified. SunHive resolved the original link after restart and retrieved both images inline. | Keep stale, duplicate and uncertain-write coverage. Native Immich stacking for this remote flow remains optional follow-up. |
| 4. Verify and release | The pilot and its merged changes passed the focused Blacksmith batch. | Qualify the packaged `v0.1.0` preview, record the client and security evidence, and obtain separate publication approval. |

### Validation and integration

- Run the [inline round-trip checks](TESTING.md#inline-edit-round-trip) with generated fixtures in a disposable library or an isolated, scoped test account. Record the source disclosure, native file return, approved publication and readback separately.
- Keep source identity, capture timestamp and digest explicit through transport, staging and publication. Both disclosure and publication require trusted approval independently of OAuth and tool registration.
- Run one combined focused Blacksmith development check for the integrated revision. Full suites run only for an authorized published release.

### Follow-up scope

The next implementation batch has three parallel tracks. Build the private React operator UI, persist connections and explicit OAuth links with SQLite and private key files, and expose the existing reviewed album, asset and metadata operations remotely. Integrate them in a disposable environment with two generated owners. Verify account isolation, key rotation and link revocation, then exercise an album change, metadata update and linked image save. Use one focused Blacksmith batch on the combined revision.

Keep the existing stdio, writer, search, Pillow and Immich tools. Defer Claude client validation, broader native Immich editing, expanded conventional processing, new imaging dependencies, advanced curation, panorama, HDR, focus stacking, photo books, scheduling and general-purpose background processing. The standalone full-screen app and dedicated app hosting are dropped from the product plan. Preserve the prior experiment only as historical evidence.

The public preview qualifies one Immich version and one documented ChatGPT setup. Use the [compatibility matrix](COMPATIBILITY.md) and [release checklist](RELEASE_CHECKLIST.md) for the preview's support boundary and release evidence. M19 and M20 retain the broader stable-release goals.

## M0 — Specification and scope

**v4 target** — Update primary compatibility baseline to v4.

**Status** — Baseline merged.

Deliverables:

- Product requirements.
- Competitive feature matrix.
- Architecture specification.
- Technology decisions.
- Security model.
- Compatibility targets.
- Milestone roadmap.
- Acceptance scenarios.

**Exit criterion:** Agreed product direction and documented implementation decisions.

## M1 — Engineering foundation

**v4 target** — OpenAPI 3.1 validation.

**Release:** v0.1.0

- Establish repository.
- Configure Python packaging.
- Set up dependency management.
- Establish development instructions.
- Configure linting and type checking.
- Configure architecture tests.
- Establish CI.
- Establish documentation structure.
- Define contribution and security policies.

**Exit criterion:** A clean checkout can build and run its synthetic tests in CI.

## M2 — Immich API adapter

**v4 target** — PATCH operations, nullable fields, capability discovery.

- Authentication.
- Typed API models.
- Request transport.
- Timeout management.
- Pagination.
- Error normalization.
- Version detection.
- Capability mapping.
- Separate read and write clients.
- Version-specific contract tests.

**Exit criterion:** Synthetic Immich responses map correctly into application-domain objects.

## M3 — MCP foundation

**v4 target** — Cursor-aware continuation interfaces.

- Official MCP SDK integration.
- Local stdio.
- Streamable HTTP.
- Tool registry.
- Input schemas.
- Structured output.
- MCP image response support.
- Authentication contracts.
- Cancellation and error handling.

**Exit criterion:** An MCP client can connect to a synthetic server and execute supported tools.

## M4 — Independent test environment

**v4 target** — Disposable v4 + PostgreSQL 19 stack.

- Fake Immich API implementation.
- Synthetic photo library.
- Synthetic metadata.
- Multiple users.
- Shared albums.
- Restricted photographs.
- Mocked AI capabilities.
- Disposable real Immich integration environment.
- Version-specific test matrix.

**Exit criterion:** The full development suite runs without access to a production server.

## M5 — Privacy and authorization

**v4 target** — Updated shared-link defaults and permissions.

- Visibility policies.
- Allowed and excluded albums.
- User isolation.
- Direct asset access checks.
- Permission profiles.
- Safe logging.
- Configuration validation.
- Tool registration restrictions.

**Exit criterion:** Restricted assets remain inaccessible through every supported access path.

## M6 — Search engine

**v4 target** — Cursor pagination and dedicated count service.

**Release:** v0.2.0

- All SEA requirements.
- Person resolution.
- Combined filters.
- Similarity search.
- Timezone handling.
- Search pagination.
- Unsupported-feature reporting.

**Exit criterion:** Representative natural-language search scenarios produce the expected permitted results in synthetic data.

## M7 — Library discovery and analysis

**v4 target** — Updated response mappings and feature detection.

**Release:** v0.3.0

- All LIB requirements.
- Detailed album inspection.
- Recognized people.
- Tags.
- Geographic summaries.
- Statistics.
- Stacks.
- Duplicates.
- Processing diagnostics.

**Exit criterion:** Scoped library browsing works without exposing restricted data.

## M8 — Visual interface

**v4 target** — HDR, JPEG XL and color-space handling.

**Release:** v0.4.0

- Image retrieval policy.
- Thumbnails.
- Video poster frames.
- Contact sheets.
- Stable selection mappings.
- Resized previews.
- Metadata removal.
- Temporary caching.
- HEIC and RAW fallback behavior.

**Exit criterion:** Users can see and select photographs through compatible MCP clients, with zero original downloads during ordinary browsing.

## M9 — Read-only MVP validation

**v4 target** — Verify v4 ML functionality and production compatibility.

**Release:** v0.5.0

- Real client tests.
- Disposable Immich integration testing.
- Installation documentation.
- Docker image.
- Performance validation.
- Production read-only pilot, if approved.

This is the earliest point for an operator-approved credential.

## M10 — Approval and operation engine

M10a implements [permission-aware discovery](TOOL_REGISTRATION.md) for scoped reads. M10b provides a [session operation engine](OPERATIONS.md). The writer binds an intent and state fingerprint to a short-lived terminal approval. It inspects the state again before dispatch and blocks further mutations through that writer after an ambiguous outcome. The server can still change between inspection and dispatch. Durable history, cross-session reconciliation and remote undo remain open.

**v4 target** — Explicit field-clearing semantics.

- Change plans.
- Human approval.
- Expiring approvals.
- State revalidation.
- Operation history.
- Retry policies.
- Partial completion handling.
- Supported undo operations.

**Exit criterion:** No modification can occur without satisfying the configured approval policy.

## M11 — Processing worker, basic edits and draft versions

- M11a provides the [bounded worker](RENDERING.md) and health check.
- M11b adds bounded resizing, rotation, brightness, contrast and saturation previews for generated stdio and the explicitly configured writer.
- M11c adds session recipe branches, listing and before/after comparison. The workbench can persist generated versions locally. The writer can publish an approved JPEG preview as a new asset. Native edits, persistent remote branch history and primary selection remain open.

- Isolated runtime.
- Job contracts.
- Resource limits.
- Cancellation.
- Temporary file handling.
- Health reporting.
- No direct Immich credentials.
- Safe media decoding.

**Exit criterion:** Processing failures cannot compromise the primary MCP application or expose the library.

## M12 — Organization and metadata

**v4 target** — Bulk tag state and PATCH-based changes.

**Release:** v0.6.0

The [disposable writer scenario](../tests/integration/writer.py) exercises favorite changes and a private album lifecycle through MCP. Its fixture reviewer checks replay without a production key. Other mutation paths need their own disposable evidence. A successful mock response alone cannot establish server compatibility.

- Album creation and management.
- Design the owner-scoped lineage store and stack association. Preserve existing stack membership. Test primary selection and revert on generated assets.
- Verify prior native edit state and undo for crop, rotate and mirror before exposing them.
- Metadata modifications.
- Favorites.
- Tags.
- Ratings.
- Location changes.
- Archive controls.
- Person management.

**Exit criterion:** All supported operations pass approval, outcome verification and recovery tests using disposable assets.

## M13 — Transfers

**v4 target** — Optional native resumable uploads.

**Release:** v0.7.0

The current transfer path accepts up to four JPEGs per batch, each at most 1,500,000 bytes. It re-encodes a preview up to 1024 pixels on its longest edge. Original downloads are separate, capped at 32 MiB and confined to the operator workspace. Default memory staging ends with the session. Optional [durable staging](TRANSFERS.md) supports restart within its retention window. The transfer plan still includes native server chunking, broader input formats and supported client handoffs.

- All IO requirements.
- Upload recovery.
- Save a full-resolution derived asset with explicit consent, verified hash, version history, optional album or stack and idempotent recovery. Exercise partial association failure without deleting any asset.
- Gallery exports.
- Original access policies.
- Duplicate handling.
- Temporary storage cleanup.

## M14 — Advanced operational capabilities

**v4 target** — Updated job names and failed-job handling.

**Release:** v0.8.0

Event filing uses explicit IDs and numbering. It supports offset-aware times, padding, camera or filename prefix rules and duplicate title rejection. Verify discovery, camera time correction, dry-run summaries and durable link receipt recovery on disposable fixtures. Reprocessing acknowledges job submission. People merges may be irreversible.

- Event organization.
- Expiring share links.
- Optional trash operations.
- Recovery.
- Reprocessing.
- Face correction.
- Separately controlled person merging.

## M15 — Intelligent curation

**v4 target** — HDR-aware quality evaluation.

**Release:** v0.9.0

Current comparisons use bounded thumbnails. Matching rendered bytes cannot establish original file equality. Keep duplicate recommendations advisory. Verify quality on licensed or generated examples before extending these judgments to HDR content.

- Sharpness assessment.
- Exposure assessment.
- Burst comparison.
- Near-duplicate analysis.
- Best-photo recommendations.
- Balanced album suggestions.
- Explanation of selections.

## M16 — Advanced editing and AI

**v4 target** — Preserve color profiles and source metadata according to policy.

**Release:** v0.10.0

The synthetic local provider remains disabled. No runtime model hosting, provider credentials, separate AI billing or OpenAI API calls are part of this milestone.

- M16a passed for the ChatGPT pilot through SunHive MCP. Qualify source delivery and automatic file return separately for each additional client.
- M16b supports explicit user-selected file return and labels assisted workflows.
- M16c validates returned bytes and supports repeated edits, multiple alternatives, imported files and multiple source photos.
- M16d passed in the pilot. Separate disclosure and save reviews, M13 publication, durable M12 lineage and both persisted inline previews were verified.
- M16e extends local adjustments, geometry, codecs, color profiles and print output. Test the exact 1920 × 1080 brightness and byte-budget example in the specification.
- M16f evaluates client-native restoration, enlargement, colorization, object removal, background replacement, expansion and creative styles. Review face fidelity and artifacts.
- M16g verifies denied consent, unsupported clients, expired files, cancellation, replay and changed originals.
- M16h adds presets, reviewed batches and multi-source compositions with per-item outcomes.

**Exit criterion** — Record the end-to-end result for each supported client and mode. Only claim automatic editing after a verified save without manual file transfer. Require human visual acceptance and unchanged original hashes.

## M17 — Panorama processing

**v4 target** — Color consistency and HDR-aware source handling.

**Release:** v0.11.0

Horizontal preview stitching covers a limited set of compatible inputs. Confirm robust order, overlap, exposure, seam handling and source provenance before connecting a panorama result to an approved full-resolution upload.

- Overlap detection.
- Image sequencing.
- Alignment.
- Exposure blending.
- Cropping and leveling.
- Preview approval.
- Result upload and verification.

## M18 — Competitive feature parity

**v4 target** — Validate reference-project functionality against v4.

**Release:** v0.12.0

Every documented capability from both reference projects must be associated with:

- A requirement identifier.
- An implementation.
- A test.
- User documentation.
- A supported permission profile.
- Any intentional safety restriction.

The M18 README comparison found no changes from the pinned references. Repeat the comparison at release review. Verify behavior and edge cases on disposable v4 fixtures, including every deliberate difference in the [audit](FEATURE_PARITY.md).

## M19 — Production readiness

**v4 target** — Cross-version regression suite.

**Release:** v1.0.0-rc

- Security review.
- Performance evaluation.
- Installation and upgrade testing.
- Database migration testing.
- Backup and recovery instructions.
- Multiple client validation.
- Multiple Immich version validation.
- Dependency and license review.
- Independent documentation review.

## M20 — Stable public release

**Release:** v1.0.0

- Public repository.
- Versioned releases.
- Docker images.
- Installation guides.
- Client-specific documentation.
- Tested compatibility matrix.
- Contribution workflow.
- Security reporting process.
- Demonstration materials using synthetic photographs.

## M21 — Post-release development

**Release:** v1.x and beyond

- Intelligent automation.
- Optional scheduling.
- Client-assisted restoration workflows where verified.
- Multi-server profiles.
- Optional configuration wizard.
- Administrative web interface.
- Additional deterministic processing adapters for measured gaps.
- Photo books.
- Community feature requests.

## M22 — Remote OAuth and account isolation

Deploy a separate protected HTTPS resource with an established authorization server. Test PKCE, resource metadata, discovery, exact redirects, audience checks, client registration, scope changes, expiry and unlink. Verify ChatGPT and Claude separately. Keep existing stdio and generated HTTP behavior intact.

**Exit criterion** — Two linked test users cannot cross accounts through discovery, calls, cached results, file handles, jobs or reconnects. Reject unknown subjects and unrestricted keys. Exercise explicitly opted-in administrator and ordinary accounts with identical action grants.

## M23 — Trusted remote approval and administration

Provide browser account linking, private review of affected items, disclosure consent, plan approval, denial, expiry, cancellation and operation history. Protect sessions against forgery and replay. Keep the optional M21 setup wizard separate.

**Exit criterion** — A model cannot approve its own action. Changing an actor, source, recipe, returned image, destination, grant or expiry invalidates the plan. Revocation blocks access to pending media.

## M24 — Durable state and recovery

Use SQLite for local operation and a separately managed PostgreSQL database for remote deployments. Keep database drivers, queries and migrations in database adapters. Store protected credential references, operation journals, approval state, lineage and receipts. Define retention, cleanup, backup, key recovery and upgrade procedures. Never write to Immich's database.

**Exit criterion** — Restore a clean environment from backup. Interrupt each write boundary, including upload before lineage commit. Reconcile duplicates and partial outcomes without repeating uncertain actions or losing owner isolation.

## M25 — Bounded background processing

Queue long transfers, rendering, curation and reconciliation with owner quotas, leases, progress, cancellation, timeouts and cleanup. Separate credential-free image workers from authorized library access. Resume through a newly authenticated session. Never schedule a client-native AI conversation as a server job.

**Exit criterion** — Prove bounded memory and disk use, fair scheduling, worker restart, stale lease recovery, revocation, cancellation and per-item outcomes. Distinguish submitted Immich jobs from verified completion.

## Standalone issuer and additional MCP clients

1. Adapt Hiveway's CIMD and public-client authorization behavior to the local
   SQLite account store, with private user provisioning and explicit client links.
2. Verify discovery, consent, token exchange, refresh and revocation with two
   disposable users and different client registrations. Exercise the existing
   library permission and reviewed-write boundaries in the focused check.
3. Run one combined Blacksmith admin check. Before an operator-approved cutover,
   connect ChatGPT and Claude separately to an isolated HTTPS deployment and check
   that their callbacks and tool discovery complete. Reconnect clients when the
   issuer changes and keep the previous deployment available for rollback.
