# Local workbench

Run `uv run --frozen sunhive-immich-mcp --workbench` from a checkout in an MCP client with a trusted controlling terminal. The server uses generated scenes. No credentials, mounted library or external service are needed. The workbench cannot be combined with HTTP, pilot profiles or photo mode. Never expose its controlling terminal to the model. On a headless client, a missing terminal denies approval.

## Try a complete session

1. Search for sunset scenes and show `asset_contact_sheet`. Ask `curation_compare` to explain the measurements, then use `curation_highlights` or `curation_book`. See [curation](CURATION.md).
2. Run `edit_preview` on pick 1 with preset warm. Use the returned handle as parent for a second edit with saturation 0. Compare the two with `version_compare`. Use `edit_batch` to try a preset on up to four picks or `edit_compose` to preview a collage. See [processing limits](RENDERING.md).
3. Call `version_save` with the original sheet, number and child draft handle. Review the recipe chain and digests on the terminal. A successful save includes unsaved ancestors. The original remains primary. A matching branch reuses existing entries. An inconsistent source or output digest refuses the save.
4. Use `version_history` with the sheet and number for saved IDs. Use `version_set_primary` with a saved ID and review the request. Use `version_view` for a before and after. To revert, select the source ID as primary. Saved versions remain intact.
5. Use `transfer_download` to retrieve a generated JPEG in base64 chunks. Follow next_offset until null. Pass size and sha256 to `transfer_begin`, then send each chunk with its handle and byte offset to `transfer_chunk`. Use `transfer_status` to resume. Submit the handle and original selection to `transfer_finish` for byte comparison. This exercises duplicate detection and discards the buffer. It never adds an asset. Four simultaneous uploads of at most 1,500,000 bytes each expire after five minutes or disconnect.
6. Try [organizing](ORGANIZATION.md) a generated album. Execute its preview, check the result and request an approved undo. All metadata changes disappear on restart.

## Optional archive and recovery

By default every session uses an in-memory database. To retain generated versions, supply `--archive-dir` with an existing absolute directory owned by the operator with mode 0700. Keep it outside the checkout. Use one process per directory. Only generated JPEG previews, lineage, recipes, checksums, timestamps and primary selections persist in sunhive-demo.sqlite3. No original photos, credentials, selection handles or pending approvals are stored. Limit each source to 32 versions and the database to 64 MiB of encoded media.

The local archive checks directory permissions before opening the repository. New databases use mode 0600. An existing database and its recovery files must be owner-only regular files with mode 0600 and one link. If a previous build created a more permissive file, stop the workbench, verify ownership and secure a backup before restricting its permissions. Keep the directory and its ancestors under trusted control. The workbench does not defend against another process using the same account.

Schema initialization and branch commits each run in a transaction. A failed branch verification leaves the previous revision intact. The repository translates storage or decoding failures into an unavailable result. If opening fails, verify ownership, permissions and schema compatibility before retrying.

Stop the workbench before backup. Copy the entire private directory, including any SQLite journal, to protected storage. Restore to a separate private directory, check SQLite integrity offline and start the same build on that copy. Repeat the original search, list versions and compare stored image hashes before selecting the restored directory. Unknown schema versions fail closed. Keep the earlier executable and archive together for rollback. Do not point this flag at an Immich database.

Use `transfer_gallery` to download up to four distinct scene numbers as a deterministic ZIP with numbered JPEG previews and a JSON checksum manifest. Identical images share one file. Repeat with the same sheet, numbers and next offset, and verify the final SHA-256. No directory is written. Use `transfer_cancel` to inspect a staging handle and repeat with dry_run false to discard that buffer. Use `processing_health` to check the local decoder and edit path independently of Immich queues.
