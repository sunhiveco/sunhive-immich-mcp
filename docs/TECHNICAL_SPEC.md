# Editing and version management

The [local writer](WRITER.md) adds a separate account-wide stdio profile. Its current limits and terminal review procedure apply to all experimental remote operations. Persistent reconciliation and full-resolution version management below remain design goals.

The [tool contracts](MCP_TOOLS.md) define what clients can call today. The [roadmap](ROADMAP.md) separates draft previews from persistent writes. This specification covers both.

## Tool names and ownership

Use one lowercase `group_action` name per operation. Multiword actions use underscores. Use that exact name in discovery, allowlists, calls, examples and tests. No aliases. A prefix groups tools for people. Only the policy decision authorizes a call.

| Group | Implemented by profile | Planned examples |
|---|---|---|
| auth | auth_whoami, auth_verify_identity (identity), auth_capabilities (capabilities) | |
| search | search_photos, search_count | search_similar if reference filters prove insufficient |
| library | library_capabilities, library_inspect, library_relations | library_statistics |
| asset | asset_thumbnail, asset_preview, asset_previews, asset_contact_sheet | asset_details |
| album | | album_list, album_create, album_add_assets, album_remove_assets, album_rename |
| person, tag | | person_find, tag_list |
| transfer | | transfer_upload, transfer_download |
| operation | internal engine only | operation_preview, operation_status, operation_undo |
| edit | edit_preview (synthetic stdio) | edit_analyze, edit_suggest, edit_adjust_color, edit_resize, edit_enhance |
| version | version_list, version_compare (synthetic stdio) | version_save, version_history, version_set_primary, version_revert |
| ai | | ai_restore, ai_edit, ai_remove_object, ai_upscale |

New shortcuts must produce the same typed recipes and use the same renderer and permissions. Keep one tool when only the argument values differ. Distinguish account access in `auth_capabilities` from server features in `library_capabilities`. See [permission decisions](TOOL_REGISTRATION.md).

## Components under src/sunhive_immich

| Layer | Responsibility |
|---|---|
| domain | access.py evaluates normalized operations. processing.py validates recipes. operations.py defines immutable plans and outcomes. Local archive records carry lineage and digests. |
| ports | processing.py and operations.py define worker, reviewer and conditional backend contracts. archive.py and organization.py define the version and generated scene contracts. |
| application | registry.py applies profile rules. browse.py owns selection scope. processing.py caps work. versions.py manages session drafts. operations.py gates mutations. workbench.py and archive.py coordinate approved local saves. |
| adapters | mcp_server.py translates tool arguments. immich.py maps v4 wire types and permissions. render.py executes isolated transforms. database/sqlite implements the private local archive. Future providers implement their own ports. |
| bootstrap.py | Select and construct adapters per profile. No credentials in recipes, workers or tool arguments. |

Keep network DTOs and SDK types in adapters. Test dependencies with tests/test_architecture.py. Use generated fixtures and disposable accounts. A provider must be removable without changing the authorization path.

## From preview to saved photo

1. Resolve a numbered photo from an authorized sheet. Bind the session, owner and source. Use a bounded rendition. Recheck access before returning pixels. A draft holds recipe steps only and expires with its sheet. Draft comparison renders both sides from the same source. The [worker](RENDERING.md) limits concurrency, time, bytes and pixels.
2. For a persistent save, resolve the source again. Show a preview, source identity, proposed changes, output format and size, metadata disclosure, destinations, grouping and cost. Obtain trusted [approval](OPERATIONS.md) binding these choices to the actor, source revision, recipe digest and expiry. A draft handle never approves a change.
3. Only after approval, obtain authorized original bytes, verify the expected content digest and render at the agreed resolution. Replay from source, avoiding intermediate JPEG encodes. Keep original bytes immutable. Normalize orientation, retain an appropriate color profile or explicitly convert it, preserve selected capture metadata and strip location, private EXIF and embedded previews by default. Reject unsupported HDR or color conversions. Verify dimensions, media type and output digest.
4. Persist a pending operation before upload. Use a stable request identifier per owner, source revision, parent, recipe, output and destination. Check duplicates first. Upload a distinct derived asset and verify owner, ID and readback digest. Never claim a pre-existing match as a newly created version. On timeout, reconcile by request identifier and digest before retry. Record partial success if association fails. Resume only missing approved steps after revalidation. No implicit deletion or automatic repeat of uncertain writes.
5. Commit lineage in an owner-scoped durable store. Verify any separately approved stack and album changes. Reconcile missing or inaccessible assets without exposing hidden parents. Test interruption at every boundary, including restart between upload and lineage commit, changed album membership, a revoked scope and a repeated request.

## Version semantics

Keep an immutable root and a parent pointer per version. For example V1 corrects color, V2 removes a distracting background from V1, V3 prepares V2 for print and V4 makes a monochrome branch directly from V1. Compare siblings, parent and child, or any version with the original. A revert selects a prior rendition or proposes a new branch. Never overwrite earlier assets.

Store instance and owner, root and parent IDs, source and output hashes, derived Immich ID, recipe schema and parameters, time, actor, operation ID, engine and model version, AI label and verified association state. Redact prompts by default. Protect and back up this mapping independently of Immich stacks. Restrict history to currently visible records. A stack is optional presentation. Keep the original primary by default, require explicit approval to change it and never merge an existing stack automatically.

For native crop, rotate or mirror, read the current edit recipe first. Require reversible behavior verified on the target v4 build before enabling changes. Refuse unsupported combinations. Test create, readback and restoration of prior edits without altering source hashes. Validate candidate grants against the pinned API before registration. Native actions use asset.edit.get, asset.edit.create and asset.edit.delete individually. Stack actions need the applicable stack.read, stack.create or stack.update plus asset visibility. Album membership uses albumAsset.create or albumAsset.delete. Download, upload and verification have separate [access requirements](TOOL_REGISTRATION.md).

## Processing roadmap and acceptance

- Local adjustments cover resize, crop, mirror, leveling, perspective, white balance, temperature, exposure, contrast, highlights, shadows, saturation, vibrance, sharpness, denoise and deblur. Support presets, batch previews, JPEG, PNG, WebP, print sizing and explicit HDR handling. Start with Pillow. Evaluate libvips for larger images and OpenCV for geometry. Consider a restricted ImageMagick adapter only for missing codecs.
- AI work includes damage and scratch restoration, colorization, super-resolution, object removal, background replacement, canvas extension and cinematic or illustration styles. Evaluate Real-ESRGAN for enlargement and pinned local ComfyUI workflows for generative edits. Benchmark CPU/GPU memory, latency, identity preservation and artifacts on licensed fixtures. Check redistribution rights for each model and weight set before shipping. Never silently switch providers.
- Cloud options such as OpenAI and Gemini require separate opt-in **before sending even a preview**. Show provider, region if known, data and prompt to disclose, retention policy and cost ceiling. Decline if required terms are unknown. Use a dedicated provider adapter with scoped credentials. Record AI provenance and require visual review before save. Provider consent does not authorize upload.
- Batch processing requires an itemized plan, total limits, per-item outcomes and cancellation. Collages, HDR merges and panoramas retain every source reference. Verify ordering, overlap, seams and color consistency. Track peak memory, wall time and cancellation cleanup alongside image quality. No worker may access the library mount.
