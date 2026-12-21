# Reviewed transfers

These tools belong to the operator profile. The read-only pilot has no transfer tools. The generated workbench shares the memory staging code and never uploads. Use a trusted terminal and a dedicated private directory outside the checkout. The API key must permit each operation. Terminal approval is still required when the account is an administrator.

## Uploading a preview

1. Supply the exact byte count and lowercase SHA-256 of one JPEG to `transfer_begin`. By default each session supports four pending items of at most 1,500,000 bytes each, with a five-minute lifetime.
2. Send one or more standard base64 chunks to `transfer_chunk`. Offsets are in decoded bytes. Each chunk can contain up to 192 KiB. `transfer_status` reports the next byte offset. Repeating identical bytes is safe. `transfer_cancel` previews cancellation by default and can discard one pending buffer.
3. Pass one to four distinct handles to `transfer_upload`. It consumes each attempted buffer, verifies SHA-256, then uses the preview worker to re-encode a metadata-free JPEG of at most 1024 pixels on its longest edge. This is a lossy preview workflow. Retain your original independently.
4. Review each output digest, size, destination and verification request in the terminal. Rejecting a request stops the batch. Invalid buffers are reported individually. Unattempted handles remain available until expiry.

`version_publish` uses a sheet, number and draft handle. It replays the branch, checks source access and preview bytes again during review, and publishes a separate JPEG. Its generated filename records the source asset ID and output SHA-256. The receipt identifies the source and destination. This does not create an Immich stack, change a primary, replace an original or persist an independent version index.

Uploads require the normal browsing permissions plus `asset.upload` and `asset.download`. An optional configured album additionally requires `albumAsset.create`. Existing duplicates must have at most 25 album memberships, each private and owned. The adapter checks ownership and private sharing status. Immich's duplicate check uses SHA-1. Verification also compares the downloaded original byte for byte with the exact approved JPEG. A duplicate receives no album mutation. New uploads appear on the timeline and may trigger indexing and backup. Album assignment is a separate call with membership verification.

A result of `uncertain` stops the batch. A file may already exist even if the response was lost or album verification failed. Inspect the timeline and album before retrying. The assistant never tries to delete a partial upload. Default staging is in memory for this session. Immich receives a single multipart request per new asset.

## Recovering an interrupted upload

Enable `durable_staging=true` with uploads only on a trusted operator host. This writes pending media in plaintext to an owner-specific mode 0600 SQLite file within the workspace. Allow space for four complete reservations and the transaction journal. Use a dedicated directory for one instance and one writer process. Avoid syncing this directory. Protect the disk and backups separately.

Keep the handle returned by `transfer_begin`. After a restart with the same profile, call `transfer_status` or repeat `transfer_begin` with the same size and checksum. Resume from `received`. An identical replay of previously acknowledged data is safe. The service commits a chunk before acknowledging it. Pending handles expire 24 hours after reservation. Startup and new reservations purge expired records. Expiration does not guarantee physical erasure.

The writer consumes the staged bytes once before final review and records `uncertain` until a definite result is available. Check the timeline and album if interrupted. There is no automatic retry of a remote request. Durable mode retains up to 128 recent terminal outcomes for the remainder of each handle's lifetime. Completion removes the staged payload. Approval is never stored.

## Private exports

For one sanitized JPEG or video poster use `transfer_download_preview` with a sheet and number. For a folder of browser-ready files use `transfer_export_folder` with one to 200 distinct visible asset UUIDs. The folder supports the same JPEG or WebP format, quality and edge controls as the preview ZIP. Combined previews and manifest must fit within 64 MiB. Reduce the edge or quality for large selections. The operator reviews the asset IDs and total size. A visibility change or denied approval prevents the folder write.

The receipt names a new private directory. Its digest covers `manifest.json`, which records the input order, filenames, sizes and SHA-256 values for each generated preview. Open `preview-001.jpg` or `preview-001.webp` directly in a browser on the workspace host. Files contain no source location metadata. Age scans include folders. Cleanup checks the exact directory identity, file list and every checksum before removing the generated files. It refuses folders with unexpected files and never recursively deletes unrelated entries.

`transfer_download_original` requires `asset.read` and `asset.download` plus the normal sheet access checks. It downloads one approved image or video up to 32 MiB and verifies the server checksum before saving. The opaque `.original` file may contain sensitive metadata, including coordinates. The assistant does not open or execute it.

`transfer_export_gallery` saves one to four distinct sheet selections as a ZIP. The archive contains sanitized previews, numbered filenames and a SHA-256 manifest. Identical preview bytes share a single entry. Use `format` set to `jpeg` or `webp`, `edge` from 32 to 1024 pixels and `quality` from 1 to 95. Video selections yield posters.

For full-size files and playable videos, `transfer_export_originals` requests independent approval of an original ZIP including metadata. Supported containers are listed below. Inputs together must fit within 32 MiB minus 8 KiB for archive overhead. Both ZIP tools accept a filename template up to 48 characters containing exactly one `{number}`, optionally one `{sha256}`, and ASCII letters, digits, underscores or hyphens. The extension is generated automatically. Neither tool accepts paths.

The directory must already exist, be absolute, have mode 0700, have no symlink components and belong to the operator. Keep its ancestors trusted. Files are created exclusively with mode 0600 and random names. The MCP client receives receipts without paths or original bytes. A session tracks up to 32 files. Ensure sufficient disk capacity before exporting.

`transfer_cleanup_scan` lists verified exports at least `older_than_hours` old. It defaults to 24 hours and never deletes anything. `transfer_cleanup` accepts only a filename issued in this session. It checks ownership, file identity, permissions, size and digest. Start with the default dry run. Deleting one verified local file requires `dry_run=false` and fresh terminal approval. Session exit discards the in-memory receipts and leaves exported files in place. Manage older files directly. No arbitrary paths or URL fetches are accepted.


## Importing a local JPEG

With uploads enabled, use `transfer_import` with one to four distinct filenames. Results correspond to the submitted order. Each file follows the same normalization, individual terminal approval, duplicate checks and verification as a staged upload. The review displays the source, input SHA-256 and sanitized output SHA-256. Each input must be a JPEG of at most 1,500,000 bytes. Imported files stay in place.

- For `source="inbox"`, create a directory named `inbox` inside the configured workspace, owned by the operator with mode 0700. Place only images intended for import there. Use mode 0600 and a single link. Supply a basename such as `family-01.jpg`. The stem must start with an ASCII letter or digit and can contain up to 48 letters, digits, underscores or hyphens. The extension must be jpg or jpeg. The assistant neither lists nor traverses folders.
- For `source="export"`, supply the `file` value from a current-session original download receipt. ZIP files, previous-session exports and altered files are rejected. The resulting JPEG can differ from the downloaded original because normalization strips metadata and re-encodes the pixels.

The store opens directories and files without following symlinks, checks ownership and permissions, and rechecks file identity and exact bytes after approval. A replacement during review cancels the import even if it contains identical pixels.

## Optional byte-preserving uploads

The writer registers `transfer_import_original` only when both `uploads=true` and `originals=true` are enabled and upload permissions are available. The separate tool accepts one to four private inbox basenames or session export receipts using the same `files` and `source` arguments as `transfer_import`. The existing preview tools keep their default behavior. With this option enabled, staging accepts up to 32 MiB per item. Use `transfer_upload_original` to submit one to four completed staging handles without re-encoding. The regular preview workflow retains its 1,500,000-byte input cap.

**Originals can disclose GPS locations, timestamps, embedded previews, audio and other private data.** Review the per-file terminal warning and SHA-256 before allowing transmission. The tool verifies file identity and contents after approval and compares downloaded bytes with the authorized original. Immich receives a generated filename and upload-time file timestamps. Preserving bytes does not preserve the original filesystem attributes.

Use trusted files up to 32 MiB each. Supported signatures include JPEG, PNG, WebP and common MP4 and QuickTime MOV containers. Inbox extensions must match the detected format. Container checks are conservative and can reject valid variants. They do not validate every frame, codec or metadata field. The assistant sends the reviewed file as opaque bytes without opening it in a local decoder. Immich may process it after upload.

## Optional public HTTPS imports and client references

The writer can enable `transfer_import_url` with uploads and a nonempty `import_hosts` list of up to eight exact lowercase DNS names. Allow only trusted public image origins that serve static content. The tool accepts public HTTPS JPEG paths on port 443, up to 1,500,000 bytes. It rejects query strings, fragments, user information, explicit ports, percent escapes, dot segments and redirects. Never pass signed links, private tokens or sensitive URLs in chat.

A first terminal review shows the host and SHA-256 of the submitted URL before DNS resolution. The adapter rejects nonpublic IPv4 answers, pins a validated address for one request and authenticates the configured hostname with TLS. The origin sees the requested path and source network address. The adapter sends no Immich credentials, cookies or proxy authentication. After bounded in-memory retrieval and isolated JPEG normalization, a second review authorizes just the resulting preview. Neither approval grants future access.

`transfer_begin` returns both a handle and a `sunhive:` reference. Clients may submit the reference directly in the `handles` list of either staged upload tool. References only select local staging entries. No third-party token or client path resolver is installed.
