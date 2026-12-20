# Permission matrix

The demo accepts no API key. Intended Immich v4.0.0 permissions for future live checks derive from the [release OpenAPI document](https://github.com/immich-app/immich/blob/v4.0.0/open-api/immich-openapi-specs.json).

| Request under /api | Permission | Local policy |
|---|---|---|
| GET server/version | Public probe | Reject unsupported major versions |
| POST search/metadata and search/smart | asset.read | Fixed filters, owner and visibility recheck |
| GET assets/{id} | asset.read | Revalidate selection identity before every image |
| GET assets/{id}/thumbnail | asset.view | thumbnail or preview only, reject redirects |
| Originals, writes, admin and exports | Disabled | No corresponding tool |

Deny hidden, locked, archived, trashed, offline, explicitly excluded, unknown and other-owner items. A pilot needs tested identity binding and shared and excluded album behavior. Album, tag and person permissions require separate capability tests before enabling those tools. Never silently broaden a failed query or retry with a more privileged key.
