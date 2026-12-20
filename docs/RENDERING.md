# Rendering policy

The renderer accepts still JPEG, PNG and WebP renditions, including supplied video posters. It never opens a user path, follows a redirect or asks for another rendition. A rejected frame fails the entire selection so numbering stays stable.

| Use | Count | Input cap per frame | Output |
|---|---|---|---|
| Sheet | 1–25 | 300,000 bytes and 512 px per edge | Up to 5 × 5 numbered 240 × 204 cells |
| Single thumbnail | 1 | 300,000 bytes and 512 px per edge | Up to 320 px per edge, no enlargement |
| Preview | 1 | 4,000,000 bytes and 2048 px per edge | Up to 1024 px per edge, no enlargement |

Apply EXIF orientation and convert tagged RGB using LittleCMS to sRGB. Treat untagged colors as sRGB. Flatten transparency against a fixed background and encode fresh JPEG pixels without source EXIF or ICC data. Reject unsupported profiles, profiles over 512,000 bytes, animation and outputs over 1,500,000 bytes.

The current path supports standard dynamic range only. JPEG XL, HEIC and RAW require an upstream supported rendition. Reject high bit depth PNG, PNG cICP markers and recognized JPEG gain map markers conservatively. Marker checks may reject some SDR inputs and cannot identify every HDR encoding. Native HDR tone mapping and JPEG XL decoding remain unverified. Never request originals to work around missing codecs.

A disposable Python interpreter receives framed bytes on stdin with an empty environment, isolated imports and an eight-second subprocess timeout. Linux adds a six-second CPU limit, 512 MiB address-space limit and disabled core dumps. This does not sandbox filesystem or network access. The restricted integration path runs this worker in a separate container. See [validation](M9.md#decoder-isolation).

## M11 preview processing

A processor accepts an authorized JPEG preview up to 1,500,000 bytes and an immutable edit recipe. Two jobs can run concurrently per processor. Busy requests fail immediately. Each job runs in a new child with no inherited environment, credential, URL, path or writable workspace supplied by the caller. The service creates no image files or persistent queue. Temporary buffers are released with the job and the child exits after one operation. The local child is for synthetic use. Use the networkless container worker for approved restricted data.

The binary edit header carries a big-endian 16-bit maximum edge followed by one byte each for brightness, contrast, saturation and clockwise quarter turns. The same length-prefixed frame format as rendering follows. Validate before dispatch and again before decoding. Apply orientation and color handling, clockwise rotation in 90-degree increments, then brightness, contrast and saturation in that order. These are integer percentages from 0 to 200 with neutral value 100. Fit inside 32–1024 pixels on the longest edge with Lanczos and no enlargement. Encode a fresh metadata-free JPEG. This is a temporary SDR preview. No source changes, upload or version record are made.

Timeout or cancellation kills and reaps the direct process. Linux workers also set their own eight-second wall alarm so a detached container cannot keep decoding indefinitely if its launcher dies. A health probe exercises a generated in-worker JPEG, edit and decode without calling Immich. It returns false on saturation, launch failure, timeout or malformed probe output. A successful probe does not attest to the host's container policy.
