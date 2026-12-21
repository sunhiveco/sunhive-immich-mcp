# Engineering roadmap

Targets describe planned releases. No release has shipped. M0 and M1 form the merged baseline. M2–M8 have a merged read-only baseline. [M9 validation](M9.md) uses disposable fixtures. The CLI defaults to generated scenes. The [local pilot](PILOT.md) defaults to identity verification.

M2–M4 include the v4 adapter, two MCP transports and a disposable integration test. M5 checks identity, visibility and album overlap. M6–M7 cover typed searches, bounded counts and sheet-level discovery. M8 provides previews, thumbnails and contact sheets.

Before live validation, check direct asset sharing, redaction and worker isolation. Disposable tests cover semantic search, OCR and graphical selection. Verify each intended desktop application separately. The writer can read queue counters only with administrator opt-in and queue.read. Private face thumbnails require explicit opt-in and person.read. Native HDR and JPEG XL processing remain outside the supported rendering path. See [pilot gates](PRODUCTION_TESTING.md).

## Current development status

The generated [workbench](WORKBENCH.md) and the opt-in local stdio `writer` serve different purposes. The workbench changes generated data. The writer can operate across the configured owner's Immich library. It requires explicit configuration, individual API permissions and trusted terminal review for writes. The scoped read profiles remain read-only. HTTP serves generated scenes only.

These entries describe code in the development tree. Acceptance requires recorded results for the release revision. The milestone lists below describe the complete target scope and gates.

| Milestones | Available in development | Remaining work or evidence |
|---|---|---|
| M5–M9 | Scoped photo browsing, read profiles and writer-only [directory](COLLECTIONS.md) and [scan](INSIGHTS.md) tools | Direct asset sharing checks, large-library behavior, desktop client and rendering evidence |
| M10 | Permission-aware reads, explicit writer actions, terminal review, expiry, state fingerprints, replay prevention, generated undo and reviewed metadata undo | Durable reconciliation after disconnect, extended remote undo and concurrent-write handling |
| M11–M12 | Draft edits, local generated archive, [metadata and stack actions](METADATA.md), private albums and membership | Native reversible edits, durable remote lineage, account-wide change review and per-action v4 validation |
| M13 | [Reviewed transfers](TRANSFERS.md), local and allowlisted imports, resumable private staging, sanitized preview uploads, approved draft publication, private original and ZIP exports, session cleanup | Full-resolution derived images, native multipart sessions and reconciliation, broader formats and handoffs |
| M14 | [Expiring links and event filing](COLLECTIONS.md), selected trash and restore, job requests, queue status and people merges | Unattended event automation, per-job completion and merge side effects |
| M15 | [SDR thumbnail evaluation and rankings](CURATION.md), event and book suggestions | Original and HDR evaluation, representative visual acceptance and false-positive analysis |
| M16–M17 | Local presets, batches, compositions, horizontal stitching and [model approval contract](ENHANCEMENT.md) | Validated providers, advanced geometry, full-resolution processing and verified multi-source publication |
| M18 | [62 reference tool mappings](FEATURE_PARITY.md), permissions, tests and intentional restrictions | Compare release limits and record passing evidence for every option |
| M19–M20 | [Release checklist](RELEASE_CHECKLIST.md), archive recovery and demo guide | Compatibility matrix, independent security review, client and performance measurements, authorized release |
| M21 | Book plans, proposed event labels and offline checks of separate profiles | Scheduling, additional models, interactive configuration, administrative interface and book output |

## Dependencies

M0 and M1 establish shared contracts. M2, M3 and M4 can then advance concurrently with an independent boundary review. M5 gates user data. M6 and M7 feed M8. M9 requires all earlier gates. M10 and M11 can proceed in parallel. M12–M14 require approvals for changes. M15–M17 need safe media retrieval and processing. M18–M20 gate a stable release. M21 begins with opt-in suggestions.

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

## M10–M13 parallel work

Basic editing and version management move from M16 to M11–M13. See [technical specification](TECHNICAL_SPEC.md) for the tool groups, candidate engines, data model and acceptance cases. Use [batched focused CI](TESTING.md) during development. Reserve complete runs for published releases.

| Work | Can run alongside | Gate |
|---|---|---|
| M10a read registry and M10b operation engine | M11a isolated processor | Revocation and replay tests, no live writes |
| M11b local previews and M11c draft history | M10 reviewer design | Generated media, bounded recipes and selection isolation |
| M12 native edits, version storage and stack policy | Album controls and M13 transfer staging | Trusted reviewer, durable recovery and safe conditional writes before mutation |
| M13 version save and reconciliation | M15 offline quality experiments | Download, upload, lineage and readback verified together |
| M16 local and AI enhancements | M17 overlap and blending research | Model license, privacy, quality and resource review per provider |

Use a reasoning model for authorization design and failure analysis, a coding model for independent adapters and fixtures, and a vision-capable model for optional quality triage with synthetic images. Human reviewers own write approval and visual acceptance. Runtime model options and hardware gates are separate from development roles.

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

The current transfer path accepts up to four JPEGs per batch, each at most 1,500,000 bytes. It re-encodes a preview up to 1024 pixels on its longest edge. Original downloads are separate, capped at 32 MiB and confined to the operator workspace. Session staging cannot resume after a restart. The transfer plan still includes native server chunking, broader input formats and supported client handoffs.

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

Event filing uses explicit IDs and numbering. It supports offset-aware times, padding, camera or filename prefix rules and duplicate title rejection. Automatic discovery, clock correction and pre-execution camera summaries remain open. Link revocation requires an unchanged link created in the same session. Reprocessing acknowledges job submission. People merges may be irreversible.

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

The enhancement contract currently uses synthetic providers in tests. No AI provider ships or runs through an MCP tool. A local preset does not invoke a model.

- M16e extends local adjustments, formats, geometry and print output.
- M16f evaluates local restoration, enlargement and generative edits.
- M16g gates optional remote providers on privacy, retention, disclosure and cost approval.
- M16h adds presets, reviewed batches and multi-source compositions.

**Exit criterion:** Providers pass licensed fixture tests for fidelity, resource limits, provenance, cancellation and recovery. No unapproved disclosure or automatic cloud fallback.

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
- Additional local vision models.
- Advanced restoration.
- Multi-server profiles.
- Optional configuration wizard.
- Administrative web interface.
- Additional processing adapters.
- Photo books.
- Community feature requests.

---
