# Rendering policy

The renderer accepts still JPEG, PNG and WebP renditions, including supplied video posters. It never opens a user path, follows a redirect or asks for another rendition. A rejected frame fails the entire selection so numbering stays stable.

| Use | Count | Input cap per frame | Output |
|---|---|---|---|
| Sheet | 1–25 | 300,000 bytes and 512 px per edge | Up to 5 × 5 numbered 240 × 204 cells |
| Single thumbnail | 1 | 300,000 bytes and 512 px per edge | Up to 320 px per edge, no enlargement |
| Preview | 1 | 4,000,000 bytes and 2048 px per edge | Up to 1024 px per edge, no enlargement |

Apply EXIF orientation and convert tagged RGB using LittleCMS to sRGB. Treat untagged colors as sRGB. Flatten transparency against a fixed background and encode fresh JPEG pixels without source EXIF or ICC data. Reject unsupported profiles, profiles over 512,000 bytes, animation and outputs over 1,500,000 bytes.

The current path supports standard dynamic range only. JPEG XL, HEIC and RAW require an upstream supported rendition. Reject high bit depth PNG, PNG cICP markers and recognized JPEG gain map markers conservatively. Marker checks may reject some SDR inputs and cannot identify every HDR encoding. Native HDR tone mapping and JPEG XL decoding remain unverified. Never request originals to work around missing codecs.

A disposable Python interpreter receives framed bytes on stdin with an empty environment, isolated imports and an eight-second subprocess timeout. Linux adds a six-second CPU limit, 512 MiB address-space limit and disabled core dumps. This does not sandbox filesystem or network access. Before processing untrusted live media, restrict the worker's OS identity, network and filesystem permissions separately.
