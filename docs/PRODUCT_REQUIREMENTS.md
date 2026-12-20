# Product requirements

Use Immich as the authoritative library. Search across permitted assets including unfiled items. Reuse existing AI indexes. Start with metadata and request the smallest useful rendition. Every capability below is a target pending its acceptance test. Version numbers indicate intended availability. See [milestones](ROADMAP.md) and [reference mapping](FEATURE_PARITY.md).


## Search and discovery

| ID | Requirement | Proposed version |
|---|---|---|
| SEA-01 | Natural-language semantic search | 0.2 |
| SEA-02 | Structured metadata search | 0.2 |
| SEA-03 | Date and time range search | 0.2 |
| SEA-04 | Multiple people together | 0.2 |
| SEA-05 | Album filtering | 0.2 |
| SEA-06 | Tag filtering | 0.2 |
| SEA-07 | City, state and country filtering | 0.2 |
| SEA-08 | Camera make, model and lens | 0.2 |
| SEA-09 | OCR and text inside photographs | 0.2 |
| SEA-10 | Filename and description search | 0.2 |
| SEA-11 | Favorites and rating filters | 0.2 |
| SEA-12 | Photo and video filtering | 0.2 |
| SEA-13 | Unfiled photographs | 0.2 |
| SEA-14 | Archive and visibility filtering | 0.2 |
| SEA-15 | Pagination and sorting | 0.2 |
| SEA-16 | Search using a reference photograph | 0.2 |
| SEA-17 | Random photographs with filters | 0.3 |
| SEA-18 | Relative dates and timezone handling | 0.2 |
| SEA-19 | Search external libraries | 0.3 |
| SEA-20 | Explain incomplete or unsupported results | 0.3 |

## Library browsing and analysis

| ID | Requirement | Proposed version |
|---|---|---|
| LIB-01 | Server version and capability information | 0.1 |
| LIB-02 | Library overview and statistics | 0.3 |
| LIB-03 | Matching asset counts | 0.3 |
| LIB-04 | Counts grouped by month and year | 0.3 |
| LIB-05 | Geographic statistics | 0.3 |
| LIB-06 | On-this-day memories | 0.3 |
| LIB-07 | Daily and monthly photography activity | 0.3 |
| LIB-08 | Busiest days and active days | 0.3 |
| LIB-09 | Largest files and storage analysis | 0.3 |
| LIB-10 | Folder discovery and filtering | 0.3 |
| LIB-11 | Duplicate groups | 0.3 |
| LIB-12 | Potentially reclaimable storage estimates | 0.3 |
| LIB-13 | Stacks, bursts and RAW/JPEG pairs | 0.3 |
| LIB-14 | Processing queues and failed jobs | 0.3 |
| LIB-15 | Live Photo relationships | 0.3 |
| LIB-16 | Indexing and capability diagnostics | 0.3 |

## Image viewing

| ID | Requirement | Proposed version |
|---|---|---|
| IMG-01 | Actual MCP image responses | 0.4 |
| IMG-02 | Individual thumbnails | 0.4 |
| IMG-03 | Multiple image previews | 0.4 |
| IMG-04 | Numbered contact sheets | 0.4 |
| IMG-05 | Stable selection identifiers | 0.4 |
| IMG-06 | Video poster frames | 0.4 |
| IMG-07 | EXIF orientation handling | 0.4 |
| IMG-08 | Color profile handling | 0.4 |
| IMG-09 | HEIC support | 0.4 |
| IMG-10 | RAW preview fallback | 0.4 |
| IMG-11 | Actual image dimension reporting | 0.4 |
| IMG-12 | Face thumbnails | 0.4 |
| IMG-13 | Edited rendition support | 0.4 |
| IMG-14 | Protected original retrieval | 0.7 |
| IMG-15 | Side-by-side comparisons | 0.9 |

## Album and metadata management

| ID | Requirement | Proposed version |
|---|---|---|
| ORG-01 | List and inspect albums | 0.2 |
| ORG-02 | Album covers, dates, users and statistics | 0.3 |
| ORG-03 | Create private albums | 0.6 |
| ORG-04 | Rename albums and update descriptions | 0.6 |
| ORG-05 | Change album cover and sorting | 0.6 |
| ORG-06 | Add and remove album assets | 0.6 |
| ORG-07 | Delete albums while preserving photos | 0.6 |
| ORG-08 | Favorite and unfavorite | 0.6 |
| ORG-09 | Set, reject and clear ratings | 0.6 |
| ORG-10 | Replace, append and clear captions | 0.6 |
| ORG-11 | Change capture date and timezone | 0.6 |
| ORG-12 | Shift multiple capture dates | 0.6 |
| ORG-13 | Update or clear GPS coordinates | 0.6 |
| ORG-14 | Archive and unarchive | 0.6 |
| ORG-15 | Browse and search tags | 0.2 |
| ORG-16 | Create hierarchical tags | 0.6 |
| ORG-17 | Apply and remove tags | 0.6 |
| ORG-18 | Delete tags | 0.6 |
| ORG-19 | Capture previous values for undo | 0.6 |
| ORG-20 | Stack management where supported | 0.8 |

## People and facial recognition

| ID | Requirement | Proposed version |
|---|---|---|
| PPL-01 | List recognized people | 0.2 |
| PPL-02 | Resolve names and person IDs | 0.2 |
| PPL-03 | Identify ambiguous names | 0.2 |
| PPL-04 | Find unnamed people | 0.2 |
| PPL-05 | Person statistics | 0.3 |
| PPL-06 | Recognize a configured “me” identity | 0.3 |
| PPL-07 | Update names and birth dates | 0.6 |
| PPL-08 | Favorite and hide people | 0.6 |
| PPL-09 | Change representative face | 0.6 |
| PPL-10 | Suggest missing labels | 0.9 |
| PPL-11 | Correct face assignments | 0.8 |
| PPL-12 | Merge people with explicit authorization | 0.8 |

## Uploads, downloads and exports

| ID | Requirement | Proposed version |
|---|---|---|
| IO-01 | Single asset upload | 0.7 |
| IO-02 | Batch uploads with per-file results | 0.7 |
| IO-03 | Base64 uploads | 0.7 |
| IO-04 | Chunked and resumable uploads | 0.7 |
| IO-05 | Upload status and recovery | 0.7 |
| IO-06 | Content checksum verification | 0.7 |
| IO-07 | Duplicate upload handling | 0.7 |
| IO-08 | Supported client file references | 0.7 |
| IO-09 | Protected HTTPS URL imports | 0.8 |
| IO-10 | Dedicated shared-folder imports | 0.7 |
| IO-11 | Dedicated export-folder imports | 0.7 |
| IO-12 | Automatic approved album assignment | 0.7 |
| IO-13 | Original, full-size and preview exports | 0.7 |
| IO-14 | JPEG, WebP and original format exports | 0.7 |
| IO-15 | Maximum edge and quality controls | 0.7 |
| IO-16 | Configurable filename templates | 0.7 |
| IO-17 | Gallery exports with JSON manifests | 0.7 |
| IO-18 | Export deduplication and collision handling | 0.7 |
| IO-19 | Video poster and playable video exports | 0.7 |
| IO-20 | Export cleanup with dry runs | 0.7 |
| IO-21 | Metadata and GPS removal | 0.7 |
| IO-22 | Interrupted transfer recovery | 0.7 |
| IO-23 | Cross-application file handoffs | 0.7 |

## Advanced organization and administration

| ID | Requirement | Proposed version |
|---|---|---|
| ADV-01 | Create expiring share links | 0.8 |
| ADV-02 | Revoke application-created share links | 0.8 |
| ADV-03 | Metadata-hidden sharing | 0.8 |
| ADV-04 | Move assets to trash | 0.8 |
| ADV-05 | Restore selected trashed assets | 0.8 |
| ADV-06 | Refresh faces | 0.8 |
| ADV-07 | Refresh metadata | 0.8 |
| ADV-08 | Regenerate thumbnails | 0.8 |
| ADV-09 | Request video transcoding | 0.8 |
| ADV-10 | Event-based album creation | 0.8 |
| ADV-11 | Camera and filename matching rules | 0.8 |
| ADV-12 | Event timezone and padding | 0.8 |
| ADV-13 | Configurable event album numbering | 0.8 |
| ADV-14 | Existing-event and duplicate-album detection | 0.8 |
| ADV-15 | Camera clock correction using filenames | 0.8 |
| ADV-16 | Dry-run event summaries by camera | 0.8 |

## Curation, editing and future automation

- M15 groups exact and near duplicates separately. Compare bursts, sharpness, exposure and variety. Separate measurements from subjective recommendations. No automatic deletion.
- EDIT-01 (M11) previews bounded local adjustments. VER-01 (M11) branches, lists and compares session recipes.
- EDIT-02 (M12) gates native crop, rotate and mirror on reversible prior state. VER-02 (M12–13) preserves lineage, optional grouping and primary selection. VER-03 (M13) verifies distinct derived photos, recovery and non-destructive revert.
- EDIT-03 (M16) covers advanced local corrections and formats. AI-01 (M16) labels restoration and generative edits. AI-02 requires separate cloud disclosure consent. EDIT-04 covers bounded presets and batches. See [technical specification](TECHNICAL_SPEC.md).
- M17 locates a set of overlapping photographs using time, place and content. Confirm the selection. Infer order from overlap, align, level, blend, crop and inspect seams. Show a preview and upload an approved derived asset to a designated album. Verify membership and original hashes. Use only synthetic or licensed fixtures in CI.
- M21 suggests event collections, highlights, labels and photo books. Scheduling, sharing and unattended writes each require separate opt-in.

## Acceptance boundaries

Search results must explain missing capabilities and unsupported combinations. Bind ambiguous names to confirmed people. Preserve timezone semantics for relative dates. For large sets use stable numbered sheets and progressive disclosure. A preview must never silently promote itself to an original. Exclude unauthorized content across counts, faces, cached pages and exports.

Before any mutation, show the affected set and intended changes, bind approval to the plan and actor, expire it, recheck permissions and state, and report partial failures. Track minimal prior state for supported undo and explicitly flag irreversible actions. Preserve originals by default.
