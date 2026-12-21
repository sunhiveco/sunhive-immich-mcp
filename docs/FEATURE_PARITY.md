# M18 reference feature audit

**Parity remains open.** This inventory compares the documented behavior of 62 reference tools with the SunHive source and test cases in this tree. It links [product requirements](PRODUCT_REQUIREMENTS.md) to [roadmap targets](ROADMAP.md). “Implemented” identifies a callable path for the core behavior. “Partial” identifies narrower behavior or an unimplemented option. Neither status implies release acceptance. Test links identify coverage to inspect. They do not certify a passing run, a production deployment or upstream interoperability.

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
| T | Writer [reviewed transfers](TRANSFERS.md) with a private workspace and explicit upload or download configuration | [Transfer service](../src/sunhive_immich/application/remote_transfers.py), [v4 transfers](../src/sunhive_immich/adapters/v4/transfers.py) | [Transfers](../tests/test_remote_transfers.py), [staging](../tests/test_workbench.py) |

The scoped pilot and capabilities profiles enforce one album and reviewed asset IDs. The opt-in local stdio `writer` profile covers the configured owner's library and can change Immich. Searches exclude hidden, archived, trashed and offline items. A sheet holds at most 25 visible items. Writer reports can scan up to four pages. Check `complete` before reporting totals. The [generated workbench](WORKBENCH.md) uses independent generated data.

Writer action names below are arguments to `operation_preview`. Use `operation_actions` to check local policy and grants. Execution requires trusted terminal approval. See the [writer](../src/sunhive_immich/application/writes.py), [writer tests](../tests/test_writer.py) and [operation tests](../tests/test_operations.py). Remote writes can race another edit, and a lost response may leave a change in effect. There is no guaranteed remote undo. Permanent asset deletion stays disabled.

## [snickery/immich-library-mcp](https://github.com/snickery/immich-library-mcp/blob/f4f3b3ecaa179b7025cf723d86da0378a8fe412f/README.md)

| Reference tool | Target and requirements | Status and evidence | SunHive behavior and remaining gaps |
|---|---|---|---|
| `immich_search` | M6 SEA-01–20 | Partial R | `search_photos` combines metadata, smart search, references, OCR and date filters. Timeline only, cursor paging and UUID filters. Demo semantics are approximate. |
| `immich_count` | M6 LIB-03–04 | Partial R, S | `search_count` checks up to four pages. `library_overview` groups by year and month over the bounded scan. |
| `immich_get_asset` | M7 LIB-15, IMG-05, SEA-09 | Partial C, D, S | `asset_lookup` resolves IDs to a sheet for `asset_details`. Live pairs need both members. Raw OCR, full EXIF and GPS are withheld. |
| `immich_view` | M8 IMG-01–03, IMG-06–11 | Partial I | `asset_thumbnail`, `asset_preview` and `asset_previews` return bounded JPEGs. Four previews per batch. HEIC and RAW require upstream renditions. |
| `immich_contact_sheet` | M8 IMG-04–05 | Partial I | `asset_contact_sheet` uses fixed geometry. Search supplies the numbered key. No configurable grid or 50-item layout. |
| `immich_people` | M7 PPL-01–05 | Partial A, S | `person_find` includes unnamed people. `library_lookup` provides counts for visible labels. Hidden and shared directory records are excluded. |
| `immich_albums` | M7 ORG-01–02 | Partial A, S | `album_list` returns private albums and counts. `library_lookup` gives dates on scanned results. No ordering by size or date. |
| `immich_places` | M7 LIB-05 | Partial S, C | `library_overview` and `library_statistics` group city and country. State is a search filter only. |
| `immich_memories` | M7 LIB-06 | Partial S, D | `library_overview` and `library_inspect` accept `on_day` for earlier anniversaries within the scan or sheet. No server memory feed. |
| `immich_overview` | M7 LIB-01–05 | Partial S, R | `library_overview` provides authorized totals and activity. `library_capabilities` reports server features. Index completeness is unknown. |
| `immich_download` | M13 IO-13, IO-23, IMG-14 | Partial T | `transfer_download_original` verifies and saves an image or video up to 32 MiB in the private workspace. No arbitrary shared destination or original bytes in chat. |
| `immich_export` | M13 IO-13–19, IO-21 | Partial T | `transfer_export_gallery` saves a ZIP with up to four sanitized previews, deduplicated JPEGs and a manifest. No filename templates or playable video gallery. |
| `immich_export_cleanup` | M13 IO-20 | Partial T | `transfer_cleanup` verifies a single current-session export, previews by default and requires approval to delete. No age scan. |
| `immich_duplicates` | M7 LIB-11–12 | Partial S, C | `library_overview` estimates savings for visible groups. `curation_compare` separates thumbnail matches. No proof of original equality or global keeper ranking. |
| `immich_large_assets` | M7 LIB-09 | Partial S | `library_largest` ranks up to 25 known sizes above an inclusive byte threshold within the scan. |
| `immich_random` | M7 SEA-17 | Partial R | `search_photos` accepts random sampling. Single page, incompatible with sort or semantic search. |
| `immich_stacks` | M7 LIB-13 | Partial S, D | `library_overview` and `library_inspect` find stacks, bursts and RAW/JPEG pairs. No expansion beyond authorized matches. |
| `immich_activity` | M7 LIB-07–08 | Partial S, D | `library_overview` and `library_inspect` group capture dates and identify busiest days. Upload dates absent. |
| `immich_processing_status` | M14 LIB-14, LIB-16 | Implemented A | `processing_status` reports server-wide active, waiting, delayed, completed and failed counts. Requires administrator opt-in and queue.read. Job contents excluded. |
| `immich_folders` | M7 LIB-10 | Partial S, R related | `library_overview` counts parent names. `search_photos` filters by exact parent. Identically named folders can merge. No full paths. |
| `immich_album` | M7 ORG-01–02 | Partial A, S | `album_details` returns description, cover ID, order and count. `library_lookup` gives visible membership and dates. No shared-user directory. |
| `immich_person` | M7 PPL-02–05, IMG-12 | Partial A, S | `person_details` shows name and favorite status. `library_lookup` counts scanned matches. No face thumbnail. |
| `immich_update_assets` | M12 ORG-08–14, ORG-19 | Partial M | `favorite`, `rating`, `caption`, `capture_time`, `shift_seconds`, `location` and archive actions accept one field per asset. `operation_batch_preview` binds up to 25 distinct assets. No coordinate clearing or remote undo. |
| `immich_tag_assets` | M12 ORG-16–17 | Partial M | `create_tag` optionally takes an existing parent. `tag` and `untag` apply one existing tag to at most 25 IDs. No implicit hierarchy creation. |
| `immich_delete_tag` | M12 ORG-18 | Partial M | `delete_tag` removes an account-wide leaf tag and its assignments. Tags with children are refused. |
| `immich_create_album` | M12 ORG-03 | Partial A | `album_create` checks title collisions and accepts up to 25 initial members. Description is a separate action. |
| `immich_update_album` | M12 ORG-04–05 | Partial A | `album_rename`, `album_description`, `album_cover` and `album_sort` act separately. Requires full private membership verification within 25 items. |
| `immich_album_assets` | M12 ORG-06 | Partial A | `album_add` and `album_remove` require separate approvals. Readback verifies the resulting private membership and checks removed assets remain accessible. |
| `immich_delete_album` | M12 ORG-07 | Partial A | `album_delete` checks album absence and original accessibility. Only private albums with fully verified membership. |
| `immich_update_person` | M12 PPL-07–09 | Partial M | `rename_person`, `person_birthday`, `hide_person` and `favorite_person` require an unshared, unlinked record. No representative face selection. |
| `immich_merge_people` | M14 PPL-12 | Partial M | `merge_people` accepts ordered IDs and verifies acknowledgements. Irreversible effects cannot be fully audited across face clusters. |
| `immich_upload` | M13 IO-01, IO-06–07, IO-10–12 | Partial T | `transfer_import` consumes private inbox JPEGs or current-session original receipts. Re-encoding, duplicate checks and optional configured album placement apply. `transfer_import_original` preserves supported image and video bytes from private files only. |
| `immich_reprocess` | M14 ADV-06–09 | Partial M | `reprocess` requests face or metadata refresh, thumbnail regeneration or video transcoding on up to 25 assets. Submission alone cannot confirm completion. |

## [mikesimone/immich-mcp](https://github.com/mikesimone/immich-mcp/blob/621a74d232f1ec54cde30121e3614507facd81d3/README.md)

| Reference tool | Target and requirements | Status and evidence | SunHive behavior and remaining gaps |
|---|---|---|---|
| `get_server_info` | M7 LIB-01, LIB-16 | Partial R | `library_capabilities` gives contract and features. `auth_capabilities` reports limits in capability mode. No prefix-based sharing policy. |
| `search_assets` | M6 SEA-01–15 | Partial R | `search_photos` combines filters and cursor paging. Visibility follows the selected profile. No client-specific album prefixes. |
| `get_asset` | M7 IMG-05, ORG-01, PPL-02 | Implemented C, S | `asset_lookup` verifies IDs and creates a numbered sheet. `asset_details` supplies selected metadata and relationships. |
| `get_asset_image` | M8 IMG-01–03, IMG-11 | Implemented I, S | `asset_lookup` supplies a verified sheet for `asset_preview` and `asset_thumbnail`. Only bounded renditions reach the client. |
| `list_albums` | M7 ORG-01 | Implemented A | `album_list` pages through private owned albums with optional name filtering, including empty albums. |
| `get_album` | M7 ORG-01–02 | Partial A, R | `album_details` resolves exact IDs. Use `search_photos` with an album filter for visible contents. Shared albums excluded. |
| `create_album` | M12 ORG-03 | Partial A | `album_create` supports private groups, including empty albums. Add descriptions separately. |
| `update_album` | M12 ORG-04 | Implemented A | `album_rename` and `album_description` each require a plan and verified private membership. |
| `add_assets_to_album` | M12 ORG-06 | Partial A | `album_add` accepts distinct new members. The final set can contain up to 25 assets. |
| `remove_assets_from_album` | M12 ORG-06 | Partial A | `album_remove` removes only existing members from a verified private set and checks asset accessibility. |
| `upload_asset` | M13 IO-01, IO-03, IO-08–09, IO-12 | Partial T | `transfer_upload` handles staged JPEGs. `transfer_import` accepts protected local JPEGs. An additional original import option supports private media. Optional album assignment. No URL or client-reference fetching. |
| `upload_assets` | M13 IO-02, IO-12 | Partial T | `transfer_upload` and `transfer_import` accept one to four items with separate review and outcomes. Uncertain results stop the batch. |
| `begin_upload` | M13 IO-04, IO-22 | Partial T | `transfer_begin` reserves a session buffer for up to 1,500,000 bytes with an expected SHA-256. No remote multipart session. |
| `upload_chunk` | M13 IO-03–04 | Partial T | `transfer_chunk` accepts replay-safe base64 chunks up to 192 KiB decoded. Video requires original import. |
| `finish_upload` | M13 IO-06–07 | Partial T | `transfer_upload` verifies input, sanitizes a preview JPEG and requests upload approval. Existing duplicates receive no album changes. |
| `get_upload_status` | M13 IO-05, IO-22 | Partial T | `transfer_status` reports pending bytes for five minutes. No durable upload history or restart recovery. |
| `set_caption` | M12 ORG-10 | Implemented M | `caption` replaces or clears. `append_caption` extends existing text. Result capped at 512 characters. |
| `update_asset_metadata` | M12 ORG-08–11 | Partial M | `favorite`, `rating`, `caption` and `capture_time` allow individual or ordered batch plans on distinct assets. |
| `set_archived` | M12 ORG-14 | Implemented M | `archive` and `unarchive` set visibility on an owned asset by ID. The timeline search excludes archived records. |
| `list_people` | M7 PPL-01–05 | Partial A, S | `person_find` lists visible unshared people. `library_lookup` supplies bounded counts. No library-wide frequency order. |
| `name_person` | M12 PPL-07 | Implemented M | `rename_person` updates a private unlinked record by exact ID. Empty text clears its name. |
| `list_tags` | M7 ORG-15 | Implemented A | `tag_list` matches name or hierarchy. `tag_details` resolves parent and full name. |
| `tag_assets` | M12 ORG-16–17 | Partial M | `tag` applies one existing tag per plan. Creating a tag requires a separate action. |
| `untag_assets` | M12 ORG-17 | Partial M related | `untag` removes a known tag from up to 25 confirmed members. Dedicated removal round trip pending. |
| `create_share_link` | M14 ADV-01, ADV-03 | Partial A | `share_create` requires explicit expiry within seven days. Individual assets only. Upload, download and metadata display are disabled. The immediate receipt contains a sensitive bearer path. |
| `revoke_share_link` | M14 ADV-02 | Partial A | `share_revoke` checks an unchanged link created by this session. Later revocation requires Immich directly. |
| `get_duplicates` | M7 LIB-11 | Partial S, D | `library_overview` and `library_inspect` list candidate groups with at least two visible matches. |
| `delete_assets` | M14 ADV-04–05 | Partial M | `trash` requires positive retention. `restore` targets selected IDs. Stacks, live pairs and external library assets are refused. |
| `file_event_pictures` | M14 ADV-10–16 | Partial A, C | `curation_events` suggests collections. `event_file` checks explicit IDs against time, padding and camera or filename rules. Manual numbering, title collision checks and post-write camera counts. No clock correction or automatic discovery. |

## Remaining release checks

Review [integration coverage](INTEGRATION.md) against a disposable v4 deployment. The [smoke fixture](../tests/integration/smoke.py) includes a [disposable MCP writer scenario](../tests/integration/writer.py) for favorite changes and private album creation, rename, membership changes and deletion. Record its result separately from direct API checks. Exercise unsupported combinations, revoked permissions, interrupted transfers, duplicates, stale approvals and reconciliation of uncertain outcomes. Link passing CI results to the release revision and document deliberate restrictions before calling any row equivalent. Keep production testing subject to [separate approval](PRODUCTION_TESTING.md).
