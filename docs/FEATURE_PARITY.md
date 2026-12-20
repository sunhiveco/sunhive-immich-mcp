# M18 reference feature audit

**Parity remains open.** This inventory compares the documented behavior of 62 reference tools with the SunHive source and test cases in this tree. It links [product requirements](PRODUCT_REQUIREMENTS.md) to [roadmap targets](ROADMAP.md). A row marked partial describes a narrower behavior. A simulation exercises generated data only. A gap has no equivalent callable implementation. Test links identify coverage to inspect. They do not certify a passing run, a production deployment or upstream interoperability.

## Upstream changes since the original review

The GitHub connector returned identical README blob IDs for the pinned commits below and each repository's default branch at the M18 review. No new README features were found. Changes outside the READMEs were not assessed.

| Reference | Pinned and default README blob |
|---|---|
| [snickery default](https://github.com/snickery/immich-library-mcp/blob/main/README.md) | `d1ab0184bc1a6167663519fedd7017a14bfe33b1` |
| [mikesimone default](https://github.com/mikesimone/immich-mcp/blob/main/README.md) | `0d3abd7333d0685d799b77d991d8f39671682f75` |

## Profiles and evidence

Each evidence code maps a row to a profile, implementation, user guide and test file. “Related” means the cited suite exercises the surrounding workflow and the specific case still needs a test. A dash means no supported profile or acceptance test. See [permissions](PERMISSIONS.md) and [registration policy](TOOL_REGISTRATION.md).

| Code | Profile and user guide | Implementation | Test coverage |
|---|---|---|---|
| R | [Read tools](MCP_TOOLS.md) in the synthetic demo, [pilot](PILOT.md) with photos and permitted capabilities with photos | [Browse](../src/sunhive_immich/application/browse.py), [MCP](../src/sunhive_immich/adapters/mcp_server.py) | [Read boundaries](../tests/test_read_contract.py), [search fixtures](../tests/test_demo.py), [stdio](../tests/test_stdio.py), [key changes](../tests/test_registry.py) |
| D | Same read profiles, [sheet discovery](MCP_TOOLS.md) | [Discovery](../src/sunhive_immich/application/discovery.py) | [Discovery](../tests/test_discovery.py), [stdio](../tests/test_stdio.py) |
| I | Same read profiles with rendition permission, [image limits](RENDERING.md) | [Renderer](../src/sunhive_immich/adapters/render.py) | [Image safety](../tests/test_render.py), [stdio](../tests/test_stdio.py) |
| C | Generated `--workbench` only, [curation](CURATION.md) | [Curation](../src/sunhive_immich/application/curation.py) | [Curation](../tests/test_curation.py) |
| O | Generated `--workbench` only, [organization](ORGANIZATION.md) and [approvals](OPERATIONS.md) | [Generated store](../src/sunhive_immich/application/organization.py) | [Action cases](../tests/test_organization.py), [approval handling](../tests/test_operations.py) |
| T | Generated `--workbench` only, [transfer walkthrough](WORKBENCH.md) | [Transfer staging](../src/sunhive_immich/application/transfers.py), [workbench](../src/sunhive_immich/adapters/workbench.py) | [Session transfers and round trip](../tests/test_workbench.py) |

Real photo reads enforce the configured owner, one album and reviewed asset IDs. Searches exclude hidden, archived, trashed and offline items. A sheet holds at most 25 visible items. Its statistics cover just those items. Organization action names below are values passed to `operation_preview`. Execution requires separate human review at the terminal. No profile writes to Immich. Permanent deletion stays disabled.

## [snickery/immich-library-mcp](https://github.com/snickery/immich-library-mcp/blob/f4f3b3ecaa179b7025cf723d86da0378a8fe412f/README.md)

| Reference tool | Target and requirements | Status and evidence | SunHive behavior and remaining gaps |
|---|---|---|---|
| `immich_search` | M6 SEA-01–20 | Partial R | `search_photos` supports metadata, smart search, references and date filters. Limited visibility, cursor paging and UUID filters. The demo approximates semantic matches. |
| `immich_count` | M6 LIB-03–04 | Partial R, C | `search_count` counts up to four pages and flags lower bounds. `library_statistics` groups one sheet by year or month. |
| `immich_get_asset` | M7 LIB-15, IMG-05, SEA-09 | Partial C, D | `asset_details` returns selected metadata. `library_inspect` pairs visible live assets. Raw OCR, full EXIF and GPS are withheld. |
| `immich_view` | M8 IMG-01–03, IMG-06–11 | Partial I | `asset_thumbnail`, `asset_preview` and `asset_previews` return bounded JPEGs. Four previews per batch. HEIC and RAW require upstream renditions. |
| `immich_contact_sheet` | M8 IMG-04–05 | Partial I | `asset_contact_sheet` uses fixed geometry. Search supplies the numbered key. No configurable grid or 50-item layout. |
| `immich_people` | M7 PPL-01–05 | Partial D | `library_relations` resolves visible names and IDs with counts. No global hidden or unnamed directory. |
| `immich_albums` | M7 ORG-01–02 | Partial D | `library_relations` provides visible memberships and dates. No account-wide ordering by size or date. |
| `immich_places` | M7 LIB-05 | Partial D, C | `library_inspect` and `library_statistics` group city and country. State is a search filter only. |
| `immich_memories` | M7 LIB-06 | Partial D | `library_inspect` with `on_day` finds earlier anniversaries. No server memory feed. |
| `immich_overview` | M7 LIB-01–05 | Partial D, R | `library_inspect` and `library_capabilities` report sheet totals and features. No global inventory. |
| `immich_download` | M13 IO-13, IO-23, IMG-14 | Simulation T | `transfer_download` returns generated JPEG chunks. Original and shared-folder delivery absent. |
| `immich_export` | M13 IO-13–19, IO-21 | Partial T | Generated preview ZIP and manifest via `transfer_gallery`. No folder export, template, video or original access. |
| `immich_export_cleanup` | M13 IO-20 | Partial T | `transfer_cancel` previews or discards one generated staging buffer. No filesystem deletion or age scan. |
| `immich_duplicates` | M7 LIB-11–12 | Partial D, C | `library_inspect` estimates savings. `curation_compare` distinguishes thumbnail matches. No verified original equality or global keeper ranking. |
| `immich_large_assets` | M7 LIB-09 | Partial D | `library_inspect` shows five largest known sizes. No minimum-size query or global order. |
| `immich_random` | M7 SEA-17 | Partial R | `search_photos` accepts random sampling. Single page, incompatible with sort or semantic search. |
| `immich_stacks` | M7 LIB-13 | Partial D | `library_inspect` reports visible stacks, RAW/JPEG pairs and burst hints. No expansion beyond the sheet. |
| `immich_activity` | M7 LIB-07–08 | Partial D | `library_inspect` groups capture dates. Upload dates and complete account history absent. |
| `immich_processing_status` | M14 LIB-14, LIB-16 | Partial T | `processing_health` probes the local renderer. No remote queue or failure counts. |
| `immich_folders` | M7 LIB-10 | Partial D, R related | `library_inspect` counts folder names. `search_photos` matches parent names. Identical names can merge. No full paths. |
| `immich_album` | M7 ORG-01–02 | Partial D | `library_relations` reports matching IDs, dates and visible members. Missing users, cover and complete album metadata. |
| `immich_person` | M7 PPL-02–05, IMG-12 | Partial D | `library_relations` shows matches, dates and counts. No face thumbnail or profile flags. |
| `immich_update_assets` | M12 ORG-08–14, ORG-19 | Simulation O | Actions cover favorite, rating, captions, capture time, shifts, location and archive. One action per plan, up to 25 IDs. |
| `immich_tag_assets` | M12 ORG-16–17 | Simulation O | `tag` accepts a slash-separated name. `untag` requires a known ID. No independent hierarchy store. |
| `immich_delete_tag` | M12 ORG-18 | Simulation O related | `delete_tag` requires all affected IDs. Full deletion round trip untested. |
| `immich_create_album` | M12 ORG-03 | Simulation O | `create_album` needs generated members. Empty albums unsupported. |
| `immich_update_album` | M12 ORG-04–05 | Simulation O related | `rename_album`, `album_description`, `album_cover`, `album_sort` need all affected IDs. Action-specific tests pending. |
| `immich_album_assets` | M12 ORG-06 | Simulation O related | `add_to_album` and `remove_from_album` change membership. Cannot remove the last member. |
| `immich_delete_album` | M12 ORG-07 | Simulation O related | `delete_album` removes generated relationships only. Preservation test pending. |
| `immich_update_person` | M12 PPL-07–09 | Simulation O | `rename_person`, `person_birthday`, `hide_person`, `favorite_person` need all members. Rename scope tested. Representative face unsupported. |
| `immich_merge_people` | M14 PPL-12 | Gap — | No irreversible identity merge. |
| `immich_upload` | M13 IO-01, IO-06–07, IO-10–12 | Gap — | No shared or export-folder imports. T verifies generated bytes only. |
| `immich_reprocess` | M14 ADV-06–09 | Gap — | No face, metadata, thumbnail or transcoding job submission. |

## [mikesimone/immich-mcp](https://github.com/mikesimone/immich-mcp/blob/621a74d232f1ec54cde30121e3614507facd81d3/README.md)

| Reference tool | Target and requirements | Status and evidence | SunHive behavior and remaining gaps |
|---|---|---|---|
| `get_server_info` | M7 LIB-01, LIB-16 | Partial R | `library_capabilities` gives contract and features. `auth_capabilities` reports limits in capability mode. No prefix-based sharing policy. |
| `search_assets` | M6 SEA-01–15 | Partial R | `search_photos` combines filters and cursor paging. Explicit IDs replace album-prefix visibility rules. |
| `get_asset` | M7 IMG-05, ORG-01, PPL-02 | Partial C | `asset_details` requires a sheet number. No direct arbitrary ID lookup. |
| `get_asset_image` | M8 IMG-01–03, IMG-11 | Partial I | `asset_preview` and `asset_thumbnail` provide bounded images. No original. |
| `list_albums` | M7 ORG-01 | Partial D | `library_relations` lists albums represented on the sheet. Empty albums absent. |
| `get_album` | M7 ORG-01–02 | Partial D, R | `library_relations` resolves names. `search_photos` filters by album ID within scope. No complete album record. |
| `create_album` | M12 ORG-03 | Simulation O | `create_album` requires members and creates a generated private group. |
| `update_album` | M12 ORG-04 | Simulation O related | `rename_album` or `album_description` per plan. All members required. |
| `add_assets_to_album` | M12 ORG-06 | Simulation O related | `add_to_album` needs an existing generated album. |
| `remove_assets_from_album` | M12 ORG-06 | Simulation O related | `remove_from_album` preserves assets and refuses last-member removal. |
| `upload_asset` | M13 IO-01, IO-03, IO-08–09, IO-12 | Gap — | No external, client-reference or URL import or album assignment. |
| `upload_assets` | M13 IO-02, IO-12 | Gap — | No batch import or per-item upload outcomes. |
| `begin_upload` | M13 IO-04, IO-22 | Simulation T | `transfer_begin` reserves an in-memory verification handle. No remote upload session. |
| `upload_chunk` | M13 IO-03–04 | Simulation T | `transfer_chunk` stages bounded base64 data. No video or large-file transfer. |
| `finish_upload` | M13 IO-06–07 | Simulation T | `transfer_finish` verifies a generated rendition, then discards it. No new asset. |
| `get_upload_status` | M13 IO-05, IO-22 | Simulation T | `transfer_status` reports pending bytes. Completed history and restart recovery absent. |
| `set_caption` | M12 ORG-10 | Simulation O | `caption` or `append_caption` changes generated text. Append round trip pending. |
| `update_asset_metadata` | M12 ORG-08–11 | Simulation O | `favorite`, `rating`, `caption`, `capture_time` use separate reviewed plans. |
| `set_archived` | M12 ORG-14 | Simulation O | `archive` and `unarchive` act on generated rows. No archive access in the pilot. |
| `list_people` | M7 PPL-01–05 | Partial D | `library_relations` orders visible labels by name. No ranking by library-wide frequency. |
| `name_person` | M12 PPL-07 | Simulation O | `rename_person` requires every generated member. No standalone face records. |
| `list_tags` | M7 ORG-15 | Partial D | `library_relations` supports substring search over tags present on the sheet. |
| `tag_assets` | M12 ORG-16–17 | Simulation O | `tag` applies one tag per reviewed plan. |
| `untag_assets` | M12 ORG-17 | Simulation O related | `untag` requires an existing ID and preserves the last member. |
| `create_share_link` | M14 ADV-01, ADV-03 | Gap — | No public link creation or external disclosure. |
| `revoke_share_link` | M14 ADV-02 | Gap — | No link ownership registry or revocation tool. |
| `get_duplicates` | M7 LIB-11 | Partial D | `library_inspect` shows candidate groups with at least two visible members. |
| `delete_assets` | M14 ADV-04–05 | Simulation O | `trash` and `restore` affect generated rows. No server retention policy or permanent deletion. |
| `file_event_pictures` | M14 ADV-10–16 | Partial C | `curation_events` suggests time-based collections. No camera rules, clock correction, padding, duplicate-album checks, numbering or automatic filing. |

## Remaining release checks

Review [integration coverage](INTEGRATION.md) against a disposable v4 deployment. Direct API checks in the [smoke fixture](../tests/integration/smoke.py) cannot establish that an MCP client can perform the corresponding action. Exercise unsupported combinations, revoked permissions, interrupted transfers, retries, duplicates and per-action undo. Link passing CI results to the release revision and document deliberate restrictions before calling any row equivalent. Keep production testing subject to [separate approval](PRODUCTION_TESTING.md).
