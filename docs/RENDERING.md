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

Each edit starts with a fixed binary header (big-endian struct `>HBBBBBbbbBbB4B`). It carries the maximum edge, brightness, contrast, saturation, clockwise quarter turns, preset index, warmth, shadows, highlights, sharpness, straightening angle, mirror flag and four crop percentages. The same length-prefixed frame format as rendering follows. The parent and child validate the fields before decoding. Deploy matching parent and worker builds together. These temporary SDR previews create no version record, upload or source change.

Timeout or cancellation kills and reaps the direct process. Linux workers also set their own eight-second wall alarm so a detached container cannot keep decoding indefinitely if its launcher dies. A health probe exercises a generated in-worker JPEG, edit and decode without calling Immich. It returns false on saturation, launch failure, timeout or malformed probe output. A successful probe does not attest to the host's container policy.

## Advanced preview edits

1. Normalize orientation and color as above. Rotate clockwise in quarter turns, optionally mirror left to right, then straighten by −15 to +15 clockwise degrees with a centered crop to avoid empty corners.
2. Crop the transformed image by left, top, right and bottom percentages from the top-left corner. Coordinates refer to the retained rectangle. The default is `(0, 0, 100, 100)`.
3. Apply a preset. In wire order, `natural` leaves colors alone, `vivid` increases saturation and contrast, `monochrome` converts to gray, `restore` applies median filtering and automatic contrast, and `warm` and `cool` adjust color temperature. Restoration can smooth fine details. All presets use local image processing.
4. Adjust warmth, shadows and highlights (−100 to 100, neutral 0), then brightness, contrast and saturation (0 to 200, neutral 100). Fit the longest edge within 32–1024 pixels with Lanczos and no enlargement. Apply sharpness (0 to 200, neutral 100) and encode a fresh JPEG.

Batch processing applies one recipe in input order to one to four previews. It returns results together or fails as a unit. Each edit uses its own child and the whole batch has a 16-second deadline.

## Multi-image previews

Composition takes two to four authorized JPEG previews of up to 1,500,000 bytes each in one child. The output fits within 1024 × 1024 pixels. Only collage accepts different sizes. Alignment modes require at least 48 pixels on each axis after normalization.

- **Collage** fits each picture inside its own square in a two-column grid, preserving order and aspect ratio.
- **Fusion** checks luminance correlation on reduced frames, then blends darker exposures into highlights using smoothed masks. Use aligned, stationary brackets. This produces SDR output and cannot correct subject motion.
- **Panorama** looks for horizontal overlaps of about 20–80% with small vertical offsets. It compares normalized luminance correlations in both directions, scores candidate sequences and refines translations at image resolution. It crops to the common vertical span, limits exposure compensation and feathers overlapping edges. Weak, low-texture or ambiguous matches may fail. Repeated patterns can still produce false matches. Review seams and framing before saving.

These modes do not correct lens distortion, perspective, rolling shutter or parallax. They cannot infer the horizon. Generative editing, remote providers, print exports and HDR output are outside this worker.
