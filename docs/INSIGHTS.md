# Library insights

The opt-in owned-library stdio profile adds four read tools. They use the same authorization checks as search. No new write permissions are needed.

| Tool | Use |
|---|---|
| `library_overview` | Count photos, videos, favorites and unfiled assets. Inspect capture activity, busiest days, countries, cities, camera and folder groups, known bytes, missing sizes, five largest files, candidate duplicates, stacks, bursts, RAW/JPEG pairs and linked Live Photos. Supply `on_day` such as `2028-02-29` for earlier anniversaries. |
| `library_largest` | Rank known sizes in descending order. Set an inclusive `minimum_bytes` threshold and a `limit` of 1–25. |
| `library_lookup` | Match a name substring or exact ID within `people`, `albums` or `tags`. Return member IDs, dates and counts. Identical names remain separate. At most 50 matches are returned. |
| `asset_lookup` | Pass 1–12 distinct `asset_ids` to get a numbered sheet in the requested order. All IDs must pass authorization. Use that sheet for details and previews. |

The first three tools accept the search arguments `filters`, `text`, `favorites` and `unfiled`. Random order is unavailable. Each call checks up to four pages of 25 results. For slower servers reduce `pages` or narrow the search. Reports leave existing sheets intact.

**Check complete before reporting totals.** A false result means the report covers only the scanned pages. Even when complete, it covers authorized matches returned by the server index. The scan excludes hidden, archived, offline, trashed and foreign assets and cannot guarantee index completeness or a consistent snapshot during concurrent edits.

Dates use the capture offset returned by Immich. Memories come from calendar matches. Folder names can combine different parent paths. Sizes exclude missing measurements. Duplicate groups and stack hints require visible peers. Estimated savings assume retaining the largest candidate. These groups do not establish identical content or safe deletion.
