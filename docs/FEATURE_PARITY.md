# M18 reference feature audit

**Core coverage and release acceptance are tracked separately.** This inventory compares the documented behavior of 62 reference tools with the SunHive source and test cases in this tree. It links [product requirements](PRODUCT_REQUIREMENTS.md) to [roadmap targets](ROADMAP.md). “Implemented” identifies a callable path for the core behavior. “Partial” identifies narrower behavior or an unimplemented option. Neither status implies release acceptance. Test links identify coverage to inspect. They do not certify a passing run, a production deployment or upstream interoperability.

## Upstream changes since the original review

The GitHub connector returned identical README blob IDs for the pinned commits below and each repository's default branch at the M18 review. No new README features were found. Changes outside the READMEs were not assessed.

| Reference | Pinned and default README blob |
|---|---|
| [snickery default](https://github.com/snickery/immich-library-mcp/blob/main/README.md) | `d1ab0184bc1a6167663519fedd7017a14bfe33b1` |
| [mikesimone default](https://github.com/mikesimone/immich-mcp/blob/main/README.md) | `0d3abd7333d0685d799b77d991d8f39671682f75` |

## Profiles and evidence

Each evidence code maps a row to a profile, implementation, user guide and test file. “Related” means the cited suite exercises the surrounding workflow and the specific case still needs a test. See [permissions](PERMISSIONS.md) and [registration policy](TOOL_REGISTRATION.md).

| Code | Profile and user guide | Implementation | Test coverage |
|---|---|---|---|
| R | [Read tools](MCP_TOOLS.md) in the synthetic demo, [pilot](PILOT.md) with photos and the capabilities profile with photos and adequate grants, plus the owned-account writer | [Browse](../src/sunhive_immich/application/browse.py), [MCP](../src/sunhive_immich/adapters/mcp_server.py) | [Read boundaries](../tests/test_read_contract.py), [search fixtures](../tests/test_demo.py), [stdio](../tests/test_stdio.py), [key changes](../tests/test_registry.py) |
| D | Same read profiles, [sheet discovery](MCP_TOOLS.md) | [Discovery](../src/sunhive_immich/application/discovery.py) | [Discovery](../tests/test_discovery.py), [stdio](../tests/test_stdio.py) |
| I | Same read profiles with rendition permission, [image limits](RENDERING.md) | [Renderer](../src/sunhive_immich/adapters/render.py) | [Image safety](../tests/test_render.py), [stdio](../tests/test_stdio.py) |
| C | Generated `--workbench` and owned-account writer, [curation](CURATION.md) | [Curation](../src/sunhive_immich/application/curation.py) | [Curation](../tests/test_curation.py) |
| S | Writer [library insights](INSIGHTS.md) | [Scans](../src/sunhive_immich/application/insights.py), [lookups](../src/sunhive_immich/adapters/insights_tools.py) | [Scan bounds and visibility](../tests/test_insights.py) |
| A | Writer [directories, albums, events, sharing and queue status](COLLECTIONS.md) | [Collection policies](../src/sunhive_immich/domain/collections.py), [v4 adapter](../src/sunhive_immich/adapters/v4/collections.py) | [Collections](../tests/test_collections.py) |
| M | Writer [metadata, tags, people, stacks and jobs](METADATA.md) | [v4 mutations](../src/sunhive_immich/adapters/v4/metadata.py), [group checks](../src/sunhive_immich/adapters/v4/metadata_groups.py) | [Mutation fixtures](../tests/test_metadata.py) |
| P | [Writer reports and grids](INSIGHTS.md) and [prefix policy](TOOL_REGISTRATION.md) | [Report use cases](../src/sunhive_immich/application/reports.py), [v4 reads](../src/sunhive_immich/adapters/v4/reports.py) | [Generated reports](../tests/test_reports.py), [disposable writer](../tests/integration/writer.py) |
| T | Writer [reviewed transfers](TRANSFERS.md) with a private workspace and explicit upload or download configuration | [Transfer service](../src/sunhive_immich/application/remote_transfers.py), [v4 transfers](../src/sunhive_immich/adapters/v4/transfers.py) | [Transfers](../tests/test_remote_transfers.py), [staging](../tests/test_workbench.py) |

The pilot and capabilities profiles enforce a single album and approved IDs. The read-only prefix profile checks each membership. The owned-account writer supports explicit archive and hidden visibility and up to 100 search results. Report windows cover at most 100 matches and support continuation. The [workbench](WORKBENCH.md) uses generated content.

Writer action names below are arguments to `operation_preview`. Use `operation_actions` to check local policy and grants. Execution requires trusted terminal approval. See the [writer](../src/sunhive_immich/application/writes.py), [writer tests](../tests/test_writer.py) and [operation tests](../tests/test_operations.py). Remote writes can race another edit, and a lost response may leave a change in effect. There is no guaranteed remote undo. Permanent asset deletion stays disabled.

## [snickery/immich-library-mcp](https://github.com/snickery/immich-library-mcp/blob/f4f3b3ecaa179b7025cf723d86da0378a8fe412f/README.md)

| Reference tool | Target and requirements | Status and evidence | SunHive behavior and remaining gaps |
|---|---|---|---|
| `immich_search` | M6 SEA-01–20 | Implemented R, P | Writer search accepts timeline, opt-in archive and hidden visibility, filtered metadata, OCR, reference and smart queries. Resolve names through directories. Use cursor paging up to 100 assets. Locked content is excluded. |
| `immich_count` | M6 LIB-03–04 | Implemented R, S, P | Use library_counts for server totals or timeline months and years. The narrower search_count reports only verified visible matches. |
| `immich_get_asset` | M7 LIB-15, IMG-05, SEA-09 | Implemented C, D, S, P | Use asset_metadata for opt-in EXIF, GPS, OCR, live video association and custom fields. The ordinary asset_details stays limited. |
| `immich_view` | M8 IMG-01–03, IMG-06–11 | Implemented I, P | asset_view returns six preview images or twenty thumbnails in order with captions. Uses sanitized upstream renditions for HEIC and RAW. |
| `immich_contact_sheet` | M8 IMG-04–05 | Implemented I, P | asset_lookup and asset_contact_sheet render up to 50 items with configurable columns, tile sizes, video markers and a text legend. |
| `immich_people` | M7 PPL-01–05 | Implemented A, S | `person_find` handles unnamed people and optional account counts. Hidden entries require local opt-in and an explicit query. Shared identities stay excluded. |
| `immich_albums` | M7 ORG-01–02 | Implemented A, S | `album_list` pages through private albums with counts, available dates and name, newest or size ordering. |
| `immich_places` | M7 LIB-05 | Implemented S | library_places groups cities, states and countries, supports favorite and date filters, and retains geographic parents. |
| `immich_memories` | M7 LIB-06 | Implemented S, D, P | library_memories reads dated server memories and rechecks each selected member. library_inspect also provides sheet anniversaries. |
| `immich_overview` | M7 LIB-01–05 | Implemented S | library_overview reports counts, bytes, date spans and optional label lists. library_server supplies the version. Check complete before reporting totals. |
| `immich_download` | M13 IO-13, IO-23, IMG-14 | Implemented T | `transfer_download_preview` saves one sanitized JPEG or video poster. `transfer_download_original` verifies a selected image or video up to 32 MiB in the private workspace. The receipt names the file for local handoff. No arbitrary paths or original bytes in chat. |
| `immich_export` | M13 IO-13–19, IO-21 | Implemented T | `transfer_export_folder` saves up to 200 browser-ready previews and a manifest in a private directory. `transfer_export_gallery` creates a JPEG or WebP ZIP of up to four previews or posters with edge, quality, template and manifest controls. `transfer_export_originals` preserves supported images and playable video with their metadata. |
| `immich_export_cleanup` | M13 IO-20 | Implemented T | `transfer_cleanup_scan` filters verified session receipts by age. `transfer_cleanup` previews one removal by default and requires approval to delete. No sweeping files from other sessions. |
| `immich_duplicates` | M7 LIB-11–12 | Implemented S, C, P | library_duplicates uses server groups, checks members, shows dimensions and suggested keepers, and ranks estimated savings or copy counts within the requested page. |
| `immich_large_assets` | M7 LIB-09 | Implemented S | library_largest requests descending size order and a minimum threshold for metadata searches. It returns up to 100 authorized assets. Semantic searches rank the scanned relevance sample. |
| `immich_random` | M7 SEA-17 | Implemented R, P | Set filters.random on search_photos and request up to 50 filtered results. Random selection has no cursor, explicit ordering or semantic mode. |
| `immich_stacks` | M7 LIB-13 | Implemented S, D, P | library_stacks lists member IDs and primary assets, or expands an exact asset’s stack. Selection summaries add burst and RAW/JPEG hints. |
| `immich_activity` | M7 LIB-07–08 | Implemented S | library_activity provides capture or upload counts, timezone-aware ranges, daily or monthly buckets and busiest days within the authorized scan. |
| `immich_processing_status` | M14 LIB-14, LIB-16 | Implemented A | `processing_status` reports server-wide active, waiting, delayed, completed and failed counts. Requires administrator opt-in and queue.read. Job contents excluded. |
| `immich_folders` | M7 LIB-10 | Implemented S | library_folders counts matching parent folders by substring. Full directory paths require operator opt-in. Otherwise identical names combine. |
| `immich_album` | M7 ORG-01–02 | Implemented A, S | `album_details` offers up to 100 member IDs per page, owner-only status, date span, top cities, cover, order and description. Shared-user details stay private. |
| `immich_person` | M7 PPL-02–05, IMG-12 | Implemented A, S | `person_details` reports name, favorite flag and optional account count. `person_thumbnail` is separately gated. Shared and hidden records stay excluded from details. |
| `immich_update_assets` | M12 ORG-08–14, ORG-19 | Implemented M | update_metadata combines fields. Enable metadata_batch for up to 200 distinct edits, metadata_undo for eligible inverses and private_metadata to disclose reversible prior values. Existing coordinates can be replaced. v4 cannot clear them using null. |
| `immich_tag_assets` | M12 ORG-16–17 | Implemented M | tag_paths upserts hierarchies. tag_many and untag_many verify each path on up to 1,000 selected assets. Creating and applying paths require separate approvals. |
| `immich_delete_tag` | M12 ORG-18 | Implemented M | delete_tag deletes an account-wide leaf and verifies its absence. Review and remove descendants individually before their parent. |
| `immich_create_album` | M12 ORG-03 | Implemented A | `album_create` accepts a name, optional description and up to 1,000 member IDs. Existing titles block creation. |
| `immich_update_album` | M12 ORG-04–05 | Implemented A | `album_update` can set name, description, cover and order together after checking every membership page. |
| `immich_album_assets` | M12 ORG-06 | Implemented A | `album_add` and `album_remove` accept up to 1,000 IDs each. Each direction requires approval and verified readback. |
| `immich_delete_album` | M12 ORG-07 | Implemented A | `album_delete` verifies private membership across pages, album absence after deletion and original asset accessibility. |
| `immich_update_person` | M12 PPL-07–09 | Implemented M | Private person edits include name, visibility, favorite, birthday, color and person_face. The representative face must be unambiguous on an owned photo. v4 acknowledges the selection without exposing the resulting thumbnail source ID. |
| `immich_merge_people` | M14 PPL-12 | Implemented M | merge_people requires private unlinked records and checks ordered acknowledgements and survivor asset counts. Reconciliation cannot prove every downstream face assignment. |
| `immich_upload` | M13 IO-01, IO-06–07, IO-10–12 | Implemented T | `transfer_import` accepts private inbox JPEGs and session export receipts. `transfer_import_original` preserves supported images and videos when enabled. Verified duplicates receive no album changes. New media can enter one configured private album. |
| `immich_reprocess` | M14 ADV-06–09 | Implemented M | reprocess submits face and metadata refresh, thumbnail generation or video transcoding for up to 500 assets. The API acknowledges submission without a per-job completion ID. |

## [mikesimone/immich-mcp](https://github.com/mikesimone/immich-mcp/blob/621a74d232f1ec54cde30121e3614507facd81d3/README.md)

| Reference tool | Target and requirements | Status and evidence | SunHive behavior and remaining gaps |
|---|---|---|---|
| `get_server_info` | M7 LIB-01, LIB-16 | Implemented R, P | library_server shows version, limits and effective sharing. library_capabilities displays active prefixes in the separate read-only prefix profile. |
| `search_assets` | M6 SEA-01–15 | Implemented R, P | search_photos supports combined filters and pagination. The read-only prefixes profile checks all memberships and direct IDs. Prefix policy is separate from the owned-library writer. |
| `get_asset` | M7 IMG-05, ORG-01, PPL-02 | Implemented C, S | `asset_lookup` verifies IDs and creates a numbered sheet. `asset_details` supplies selected metadata and relationships. |
| `get_asset_image` | M8 IMG-01–03, IMG-11 | Implemented I, S | `asset_lookup` supplies a verified sheet for `asset_preview` and `asset_thumbnail`. Only bounded renditions reach the client. |
| `list_albums` | M7 ORG-01 | Implemented A | `album_list` pages through private owned albums with optional name filtering, including empty albums. |
| `get_album` | M7 ORG-01–02 | Implemented A, R | `album_details` returns metadata and paged membership by exact ID. `search_photos` accepts the album filter. Shared albums stay excluded. |
| `create_album` | M12 ORG-03 | Implemented A | `album_create` supports empty or populated private groups with optional description. |
| `update_album` | M12 ORG-04 | Implemented A | `album_update` supports a combined title and description patch with one reviewed plan. |
| `add_assets_to_album` | M12 ORG-06 | Implemented A | `album_add` accepts up to 1,000 distinct new members and checks the full private set after writing. |
| `remove_assets_from_album` | M12 ORG-06 | Implemented A | `album_remove` verifies existing members, resulting membership and continued access to originals. |
| `upload_asset` | M13 IO-01, IO-03, IO-08–09, IO-12 | Implemented T | Staged base64 and SunHive client references, private inbox and session exports. `transfer_import_url` supports public JPEGs from explicitly allowed HTTPS hosts with separate download and upload decisions. No third-party tokens, signed URLs or redirects. |
| `upload_assets` | M13 IO-02, IO-12 | Implemented T | One to four files per call with per-item receipts, optional album assignment, independent review and explicit skipped outcomes after denial or uncertainty. |
| `begin_upload` | M13 IO-04, IO-22 | Implemented T | `transfer_begin` reserves a local SHA-256-bound upload. Capacity is 1,500,000 bytes by default or 32 MiB with originals. Optional durable staging resumes after restart. Immich receives one multipart request per asset. |
| `upload_chunk` | M13 IO-03–04 | Implemented T | `transfer_chunk` accepts replay-safe base64 chunks of up to 192 KiB decoded, including video under original upload policy. |
| `finish_upload` | M13 IO-06–07 | Implemented T | `transfer_upload` sanitizes previews. `transfer_upload_original` keeps the staged media bytes when enabled. Both verify the input hash, require review and check the downloaded original. |
| `get_upload_status` | M13 IO-05, IO-22 | Implemented T | `transfer_status` reports acknowledged bytes. Durable mode retains pending state and up to 128 terminal outcomes for 24 hours from reservation. Interrupted dispatches remain uncertain. |
| `set_caption` | M12 ORG-10 | Implemented M | `caption` replaces or clears. `append_caption` extends existing text. Result capped at 512 characters. |
| `update_asset_metadata` | M12 ORG-08–11 | Implemented M | update_metadata validates combined action values and configured field grants, then verifies each requested field. Ordered batch and eligible session undo require separate opt-in. |
| `set_archived` | M12 ORG-14 | Implemented M | `archive` and `unarchive` set visibility on an owned asset by ID. The timeline search excludes archived records. |
| `list_people` | M7 PPL-01–05 | Implemented A, S | `person_find` can order all visible unshared people by descending account counts with person.statistics. Name order needs only person.read. |
| `name_person` | M12 PPL-07 | Implemented M | `rename_person` updates a private unlinked record by exact ID. Empty text clears its name. |
| `list_tags` | M7 ORG-15 | Implemented A | `tag_list` matches name or hierarchy. `tag_details` resolves parent and full name. |
| `tag_assets` | M12 ORG-16–17 | Implemented M | tag applies one ID. tag_many assigns multiple verified paths. tag_paths creates missing hierarchy in a separately approved plan. |
| `untag_assets` | M12 ORG-17 | Implemented M | untag and untag_many remove verified assignments. Generated round trips check that membership disappeared. |
| `create_share_link` | M14 ADV-01, ADV-03 | Implemented A | `share_create` applies optional album prefix policy, requires expiry within seven days and hides metadata. Sensitive link path returned once. Download and upload remain disabled. |
| `revoke_share_link` | M14 ADV-02 | Implemented A | `share_revoke` requires a matching application receipt. Optional account-scoped SQLite receipts support later sessions without storing bearer keys. |
| `get_duplicates` | M7 LIB-11 | Implemented S, D, P | Use library_duplicates with duplicate.read and independent access checks. library_inspect groups only matches visible in a selected sheet. |
| `delete_assets` | M14 ADV-04–05 | Implemented M | trash requires positive retention and forbids force. restore addresses selected IDs. Linked live photos, stack members, external-library assets and permanent deletion remain blocked. |
| `file_event_pictures` | M14 ADV-10–16 | Implemented A, C | `event_discover` previews timed or all-day matches with camera rules, clock correction, numbering, existing album candidates and counts. `event_file` creates a reviewed private album. Use `album_add` for an existing destination. |

## Remaining release checks

Review [integration coverage](INTEGRATION.md) against a disposable v4 deployment. The [smoke fixture](../tests/integration/smoke.py) includes a [disposable MCP writer scenario](../tests/integration/writer.py) for favorite changes and private album creation, rename, membership changes and deletion. Record its result separately from direct API checks. Exercise unsupported combinations, revoked permissions, interrupted transfers, duplicates, stale approvals and reconciliation of uncertain outcomes. Link passing CI results to the release revision and document deliberate restrictions before calling any row equivalent. Keep production testing subject to [separate approval](PRODUCTION_TESTING.md).
