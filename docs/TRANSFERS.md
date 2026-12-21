# Reviewed transfers

These tools belong to the operator profile. The read-only pilot has no transfer tools. The generated workbench shares the memory staging code and never uploads. Use a trusted terminal and a dedicated private directory outside the checkout. The API key must permit each operation. Terminal approval is still required when the account is an administrator.

## Uploading a preview

1. Supply the exact byte count and lowercase SHA-256 of one JPEG to `transfer_begin`. Each session supports four pending items of at most 1,500,000 bytes each, with a five-minute lifetime.
2. Send one or more standard base64 chunks to `transfer_chunk`. Offsets are in decoded bytes. Each chunk can contain up to 192 KiB. `transfer_status` reports the next byte offset. Repeating identical bytes is safe. `transfer_cancel` previews cancellation by default and can discard one pending buffer.
3. Pass one to four distinct handles to `transfer_upload`. It consumes each attempted buffer, verifies SHA-256, then uses the preview worker to re-encode a metadata-free JPEG of at most 1024 pixels on its longest edge. This is a lossy preview workflow. Retain your original independently.
4. Review each output digest, size, destination and verification request in the terminal. Rejecting a request stops the batch. Invalid buffers are reported individually. Unattempted handles remain available until expiry.

`version_publish` uses a sheet, number and draft handle. It replays the branch, checks source access and preview bytes again during review, and publishes a separate JPEG. Its generated filename records the source asset ID and output SHA-256. The receipt identifies the source and destination. This does not create an Immich stack, change a primary, replace an original or persist an independent version index.

Uploads require the normal browsing permissions plus `asset.upload` and `asset.download`. An optional configured album additionally requires `albumAsset.create`. Existing duplicates must have at most 25 album memberships, each private and owned. The adapter checks ownership and private sharing status. Immich's duplicate check uses SHA-1. Verification also compares the downloaded original byte for byte with the exact approved JPEG. A duplicate receives no album mutation. New uploads appear on the timeline and may trigger indexing and backup. Album assignment is a separate call with membership verification.

A result of `uncertain` stops the batch. A file may already exist even if the response was lost or album verification failed. Inspect the timeline and album before retrying. The assistant never tries to delete a partial upload. Chunk recovery is in memory for this session. Immich receives a single multipart request per new asset.

## Private exports

`transfer_download_original` requires `asset.read` and `asset.download` plus the normal sheet access checks. It downloads one approved image or video up to 32 MiB and verifies the server checksum before saving. The opaque `.original` file may contain sensitive metadata, including coordinates. The assistant does not open or execute it.

`transfer_export_gallery` saves one to four distinct sheet selections as a ZIP. The archive contains sanitized previews, numbered filenames and a SHA-256 manifest. Identical preview bytes share a single entry.

The directory must already exist, be absolute, have mode 0700, have no symlink components and belong to the operator. Keep its ancestors trusted. Files are created exclusively with mode 0600 and random names. The MCP client receives receipts without paths or original bytes. A session tracks up to 32 files. Ensure sufficient disk capacity before exporting.

`transfer_cleanup` accepts only a filename issued in this session. It checks ownership, file identity, permissions, size and digest. Start with the default dry run. Deleting one verified local file requires `dry_run=false` and fresh terminal approval. Session exit discards the in-memory receipts and leaves exported files in place. Manage older files directly. No arbitrary paths or URL fetches are accepted.


## Importing a local JPEG

With uploads enabled, use `transfer_import` with one to four distinct filenames. Results correspond to the submitted order. Each file follows the same normalization, individual terminal approval, duplicate checks and verification as a staged upload. The review displays the source, input SHA-256 and sanitized output SHA-256. Each input must be a JPEG of at most 1,500,000 bytes. Imported files stay in place.

- For `source="inbox"`, create a directory named `inbox` inside the configured workspace, owned by the operator with mode 0700. Place only images intended for import there. Use mode 0600 and a single link. Supply a basename such as `family-01.jpg`. The stem must start with an ASCII letter or digit and can contain up to 48 letters, digits, underscores or hyphens. The extension must be jpg or jpeg. The assistant neither lists nor traverses folders.
- For `source="export"`, supply the `file` value from a current-session original download receipt. ZIP files, previous-session exports and altered files are rejected. The resulting JPEG can differ from the downloaded original because normalization strips metadata and re-encodes the pixels.

The store opens directories and files without following symlinks, checks ownership and permissions, and rechecks file identity and exact bytes after approval. A replacement during review cancels the import even if it contains identical pixels.

## Optional byte-preserving uploads

The writer registers `transfer_import_original` only when both `uploads=true` and `originals=true` are enabled and upload permissions are available. The separate tool accepts one to four private inbox basenames or session export receipts using the same `files` and `source` arguments as `transfer_import`. The existing preview tools keep their default behavior. Staging handles cannot select this path.

**Originals can disclose GPS locations, timestamps, embedded previews, audio and other private data.** Review the per-file terminal warning and SHA-256 before allowing transmission. The tool verifies file identity and contents after approval and compares downloaded bytes with the authorized original. Immich receives a generated filename and upload-time file timestamps. Preserving bytes does not preserve the original filesystem attributes.

Use trusted files up to 32 MiB each. Supported signatures include JPEG, PNG, WebP and common MP4 and QuickTime MOV containers. Inbox extensions must match the detected format. Container checks are conservative and can reject valid variants. They do not validate every frame, codec or metadata field. The assistant sends the reviewed file as opaque bytes without opening it in a local decoder. Immich may process it after upload.
