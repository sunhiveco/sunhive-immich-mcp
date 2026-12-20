# Reviewing photos and planning a book

Only the synthetic stdio workbench registers these six read tools. Start with `search_photos` and pass its `sheet` to each call. Numbers always refer to the original sheet. A sheet contains up to 25 results and can expire or lose access. Repeat the search if that happens. The tools never save, share, schedule, print or delete anything.

| Tool | Other arguments | Result |
|---|---|---|
| `asset_details` | `number` from 1 to 25 | Capture date, size, rating, camera, location at city and country level, and up to 50 entries per visible relationship category |
| `library_statistics` | `group_by` defaults to day. Also year, month, hour, city, country, camera, lens, folder or kind | Group counts, sheet numbers, known bytes and count of unknown sizes. Missing labels are null. Dates use capture offsets |
| `curation_compare` | None | Thumbnail measurements, duplicate candidates and suggestions for co-stacked bursts |
| `curation_highlights` | `limit` from 1 to 25, default 6 | Ranked album suggestions with reasons |
| `curation_events` | `gap_hours` from 1 to 168, default 6 | Events split at gaps strictly greater than the threshold. Titles use the first date and most common city. Up to five existing tags suggest labels |
| `curation_book` | `limit` from 1 to 25, default 12. `per_page` from 1 to 6, default 2 | Top pick for the cover, plus all picks arranged chronologically in numbered pages |

For example, search with `{"limit":10}`. Call `curation_events` with that sheet and `gap_hours=36` to group the daily demo scenes. Compare the numbered contact sheet with `curation_book` using `limit=6` and `per_page=2`. Review each pick in `asset_preview` before deciding whether it belongs in the book. The book plan includes the cover image in the page sequence.

## Interpreting the results

Visual analysis skips videos. Each photo passes through the existing bounded thumbnail renderer. The application rechecks the selection after sampling. No original download or external vision service is involved.

- Measurements use an SDR thumbnail resized to a 64 × 64 grayscale grid. Sharpness is the root mean square of a four-neighbor Laplacian. Exposure indicators are mean brightness on a 0–255 scale and the fraction of pixels at or below 4 or at or above 251. Texture and noise can raise sharpness. Deliberately bright or dark scenes can score poorly.
- Exact matches refer only to identical SHA-256 digests of rendered thumbnail bytes. Near matches have distinct digests and a root mean square channel difference of at most 8 on an 8 × 8 RGB grid. Different originals can produce identical thumbnails. Immich duplicate suggestions appear separately. None of these checks verifies original file identity or HDR quality. Never use these results alone to justify deletion.
- A burst candidate uses the existing stack rule of at least three co-stacked photos with adjacent captures at most one second apart. Each burst gets a suggested pick.
- Recommendations award 20 points for a favorite, four times the rating, and up to 20 sharpness points. They subtract 25 times the clipped fraction and one sixteenth of the brightness distance from 128. A new date and a new known city each add ten points per selection round. The earliest sheet number breaks ties. Removing thumbnail matches from subsequent rounds can yield fewer suggestions than requested. All photos remain in the sheet.

The thresholds are demo heuristics. Production use needs validation on representative photos, explicit HDR handling, and a separate decision about permitted access to originals.
