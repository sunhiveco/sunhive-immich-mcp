# Tool contracts

| Tool | Input | Output |
|---|---|---|
| search_photos | Optional text up to 200 characters, favorites and unfiled booleans, limit 1–25 (default 6), optional after handle | sheet, more, count of visible items on this page, items with number, ID, kind and date |
| get_contact_sheet | sheet | Numbered JPEG with up to five columns |
| get_preview | sheet, number (one-based) | JPEG with longest side at most 1024 pixels |

For the next page repeat the same query and filters with `after` set to the previous sheet handle. The server keeps the upstream cursor private. A filtered page can be empty while more results remain. Old selections expire after five minutes or eviction. Repeat the search if the session ends or a selection becomes inaccessible. Results include no GPS, filenames, original paths or raw OCR.

Example sequence in a compatible MCP client

1. Call `search_photos` with `{"text":"sunset","limit":2}`.
2. Pass the returned sheet to `get_contact_sheet`.
3. Call `get_preview` with the same sheet and `number` 2.
4. For the next page, pass that sheet as `after` with the original text and limit.
