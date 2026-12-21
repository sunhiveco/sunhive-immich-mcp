# Permission matrix

This table describes the **read-only pilot**. The opt-in [writer](WRITER.md) has separate permission tables for [metadata](METADATA.md), [collections](COLLECTIONS.md) and [transfers](TRANSFERS.md). Each action requires key grants and operator approval regardless of account role.

The demo accepts no API key. The disposable v4.0.0 pilot uses exactly `asset.read`, `asset.view`, `album.read` and `user.read`. See the [release OpenAPI document](https://github.com/immich-app/immich/blob/v4.0.0/open-api/immich-openapi-specs.json).

| Request under /api | Permission | Local policy |
|---|---|---|
| GET server/version | Public probe | Reject unsupported major versions |
| GET api-keys/me | Current key | Reject missing or extra permissions |
| GET users/me | user.read | Require the expected owner and [explicit administrator opt-in](PILOT.md#optional-administrator-account) for admins |
| GET albums | album.read | Check asset membership and confirm each album is owned and unshared |
| POST search/metadata, search/random and search/smart | asset.read | Fixed filters, owner and visibility recheck |
| GET assets/{id} | asset.read | Revalidate selection identity before every image |
| GET assets/{id}/thumbnail | asset.view | thumbnail or preview only, reject redirects |
| Originals, writes, admin and exports | Disabled | No corresponding tool |

Deny hidden, locked, archived, trashed, offline, explicitly excluded, unknown and other-owner items. The key can access data across the account. The pilot application enforces a single album and a fixed list of reviewed asset IDs. Prefer a dedicated account with generated media only. Album checks do not establish whether an individual asset has its own share link. Person and tag names come only from authorized asset details. No global directory, jobs, download, write or admin privileges are requested. Never silently broaden a failed query or retry with a more privileged key.
