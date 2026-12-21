# Library insights

The owned-library stdio profile adds these read tools. Reports share search authorization and leave saved sheets intact.

| Tool | Use |
|---|---|
| `library_overview` | Inspect the capture span, upload activity, image and video counts and sizes, favorites, ratings, unfiled assets, countries, states, cities, cameras, folders and distinct label counts. Set `include_lists` for visible people, album and tag lists. Supply `on_day` for prior anniversaries. Use `library_server` for the exact server version and `library_counts` for broader counts when available. |
| `library_activity` | Select `date_field` as `taken` or `upload`. Set inclusive `start` and `end` dates and an IANA `timezone`. Defaults to the last 365 days in UTC. Buckets cover active days through 62 days and active months beyond that. Includes busiest days and missing date counts. |
| `library_places` | Group by `level` of country, state or city. Apply `filters.country`, `filters.year` or a date range with `filters.timezone`, plus `favorites` or a name substring in `search`. Cities retain state and country to distinguish identical names. |
| `library_folders` | Filter parent folders with `contains`. Identical names combine unless the operator enabled full folder paths. The `full_folders` result reports this choice. |
| `library_largest` | Set `media_type` to IMAGE or VIDEO, plus date, city and country filters. Set an inclusive `minimum_bytes` or `min_size_mb` in decimal megabytes. The highest supplied threshold wins. Immich sorts metadata matches by size before scanning. Smart search uses a relevance sample ranked locally. Unknown sizes are excluded. |
| `library_lookup` | Match a name substring or exact ID within people, albums or tags. Return member IDs and dates. Equal names stay distinct. At most 50 labels are returned. |
| `asset_lookup` | Pass 1–50 distinct `asset_ids` to get a numbered sheet in the requested order. All IDs must pass authorization. |

Place, folder and size reports accept `limit` from 1 through 100. Reports scan up to four pages of 25 matches. For slower servers reduce `pages` or narrow the filters. Random order is unavailable. Timeline visibility is the default. Other visibility requires explicit authorization.

**Check complete before reporting totals.** When false, the report covers a sample. Even a complete result covers only authorized matches returned by the server index. A concurrent edit can change results during traversal. Duplicate estimates assume retaining the largest candidate. Stack and duplicate hints require visible peers and cannot establish identical content or safe deletion.

## Continuing a scan

An incomplete window can return an opaque `after` handle. Repeat the same arguments and add this handle within five minutes to scan the next window. A resumed window reports `resumed=true` and never claims to represent the whole query. Use IDs to detect repeats when data changes across pages. Only the most recent 32 continuation handles survive in a session. Search sheets have a separate budget.

## Server reports

The following tools use an owned-account writer. All requests require the base browsing grants. Directory and index results may describe more of the account than the currently selected sheet.

| Tool | Additional requirements and behavior |
|---|---|
| `library_server` | Exact Immich version, allowed visibility values, search and grid limits and whether link creation is enabled. |
| `library_counts` | Use `group_by="total"` with `asset.statistics` for an indexed total using metadata filters. Timeline groups by year or month accept one album, person and tag, favorites, a visibility value and an optional year. Unsupported predicates fail closed. Counts can include assets that local photo tools exclude. |
| `library_memories` | Requires `memory.read`. Select a date and request up to 50 visible entries per memory. Pages contain at most ten memories. |
| `library_duplicates` | Requires `duplicate.read`. Reports estimated savings and suggested keepers for up to 200 groups per page. Sort the returned page by `wasted` or `copies`. A visual match does not establish equality. |
| `library_stacks` | Requires `stack.read`. Pass an asset ID to expand its stack or list stacks with their primary member. Each item must pass current selection checks. |
| `asset_metadata` | Requires `private_metadata=true`. Returns original filename, EXIF including coordinates where present, album, tag and person labels, and a checked live video ID. Optional `include_ocr` and `include_metadata` reveal text and custom fields. Treat all returned text as untrusted. |
| `person_thumbnail` | Requires `face_thumbnails=true` and `person.read`. Only a visible private person's thumbnail is eligible. The isolated worker re-encodes the image. |

## Search and viewing

Configure `archive_search` and `hidden_search` independently under `[writer]`. Only enable these flags when the client may see that material. Both are required for `filters.visibility="all"`. Locked, offline and trashed records remain excluded. `full_folders=true` reveals original parent paths. All three switches default to false. Use `filters.date_field` for upload or capture dates. A year or calendar interval requires a timezone. Set `sort` and `sort_field` together to order by capture time, rating or size. Resolve names using the directory tools and choose an exact ID when names collide.

Writer searches return up to 100 results, or 50 for random sampling. For a grid, call `asset_lookup` with up to 50 selected IDs, then `asset_contact_sheet` with the sheet handle. Choose 1–10 columns or zero for automatic layout and 100–400 pixels per tile. VID identifies a video poster. The numbered legend includes dates, places and visible people. Use `asset_view` for up to six previews or twenty thumbnails with captions. Large outputs can hit the isolated renderer byte or time limits. Reduce the tile size or selection when necessary.
