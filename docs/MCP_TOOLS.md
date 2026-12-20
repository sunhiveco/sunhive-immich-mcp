# Tool contracts

The [local pilot](PILOT.md) starts in identity mode. Call `auth_whoami` with `{}` to inspect a key without opening the photo library. Call `auth_verify_identity` with `{}` for strict verification.

The diagnostic reports the sorted permissions, distinct count, missing and extra grants, all-access flag, creation and update timestamps, account match, administrator role, profile opt-in and pilot eligibility. Unknown account fields are null without user.read or all. The update timestamp does not indicate last use. The all grant covers every permission and fails the exact-match policy. Invalid keys and inaccessible endpoints return a redacted error.

The report omits key material, labels, names, emails and UUIDs. `media_access` refers to the current MCP mode. Pilot eligibility only evaluates the identity and key policy. It never enables tools. Only the demo and explicitly approved photo mode register the tools below.

| Tool | Input | Output |
|---|---|---|
| search_photos | Optional text up to 200 characters, favorites and unfiled booleans, limit 1–25 (default 6), optional after handle and filters | sheet, more, count of visible items on this page, items with number, ID, kind and date |
| search_count | Search inputs except limit and after, no random ordering | Unique permitted count with complete flag. Four pages at most. An incomplete result is a lower bound |
| library_relations | sheet, category (people, albums or tags), optional name or ID | Up to 50 matching relationships with dates, counts and member IDs on that sheet. Resolve ambiguous names with the user |
| library_inspect | sheet, optional on_day date | Sheet statistics, locations, folder names, sizes, stacks, live pairs, duplicate candidates and anniversaries |
| library_capabilities | None | Synthetic feature flags, unavailable processing status and unknown index coverage |
| asset_thumbnail | sheet, number | JPEG up to 320 pixels on its longest side, including video posters |
| asset_previews | sheet, numbers | One to four distinct previews with dimensions in request order |
| asset_contact_sheet | sheet | Numbered JPEG with up to five columns |
| asset_preview | sheet, number (one-based) | JPEG with longest side at most 1024 pixels |

The optional `filters` object accepts people, albums and tags as arrays of UUIDs (all must match), city, state, country, make, model, lens, folder, filename, description, ocr, kind (IMAGE or VIDEO), rating, library UUID and reference asset UUID. Use sort (asc or desc) for chronological metadata searches or random for a single sample. Semantic search uses text or a reference. The demo approximates these with generated data.

Use inclusive start and end dates or a relative period (today, yesterday, last_night, last_7_days or last_30_days) with an IANA timezone. For example use `{"filters":{"relative":"yesterday","timezone":"Europe/Madrid"}}`. Image responses include pixel dimensions. See [rendering limits](RENDERING.md).

Folder filtering compares exact parent directory names after authorization and can combine identically named folders. Stack hints flag two co-stacked RAW and JPEG images or at least three photos in one stack taken at most a second apart. These are candidates only.

For the next page repeat the same query and filters with `after` set to the previous sheet handle. The server keeps the upstream cursor private. A filtered page can be empty while more results remain. Old selections expire after five minutes or eviction. Repeat the search if the session ends or a selection becomes inaccessible. Results include no GPS, filenames, original paths or raw OCR.

Example sequence in a compatible MCP client

1. Call `search_photos` with `{"text":"sunset","limit":2}`.
2. Pass the returned sheet to `asset_contact_sheet`.
3. Call `asset_preview` with the same sheet and `number` 2.
4. For the next page, pass that sheet as `after` with the original text and limit.
