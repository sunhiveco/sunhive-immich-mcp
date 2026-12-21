# Reviewed Immich v4 metadata operations

The opt-in writer uses `Metadata` for the actions below. The generated workbench has a separate in-memory store. No example requires real media. Enable only the named actions you intend to review.

The writer checks identity and grants, obtains human approval, and repeats inspection before sending one request. The adapter fingerprints the request and its inputs, including asset and visible album state. Caption append and time shifts use the values calculated during that inspection. Grant changes, stale data, missing mandatory inputs and ambiguous scope prevent execution. A rejected or incomplete response after dispatch is uncertain. Check the account before trying again. There is no remote undo guarantee or server-side conditional write. A concurrent edit can still race the last read.

## Action inputs

Use UUIDv4 IDs. Supply the listed arguments only. An ordered `ids` list contains at most 25 distinct items. Asset actions require `asset.read` and `album.read` in addition to the grants below.

| Action | Arguments | Additional grants |
|---|---|---|
| favorite | Asset target and value true or false | asset.update |
| rating | Asset target and -1, 1–5 or clear | asset.update |
| caption, append_caption | Asset target and text, up to 512 resulting characters. Empty caption clears the description. | asset.update |
| archive, unarchive | Asset target | asset.update |
| location | Asset target and decimal latitude,longitude. v4 requires numeric coordinates. | asset.update |
| capture_time, shift_seconds | Asset target and ISO timestamp with offset at millisecond precision or signed seconds | asset.update |
| trash, restore | Asset IDs | asset.delete |
| reprocess | Asset IDs and refresh-faces, refresh-metadata, regenerate-thumbnail or transcode-video | job.create |
| create_tag | Name without a slash and optional related parent tag | tag.read, tag.create |
| rename_tag, tag_color | Tag target and name or hexadecimal color. Use clear to reset color. | tag.read, tag.update |
| delete_tag | Leaf tag target | tag.read, tag.delete |
| tag, untag | Tag target and asset IDs | tag.read, tag.asset |
| rename_person, person_birthday, person_color | Person target and name, ISO date or hexadecimal color. An empty name clears it. Use clear for date or color. | person.read, person.update |
| hide_person, favorite_person | Person target and true or false | person.read, person.update |
| merge_people | Ordered person IDs, at least two | person.read, person.merge |
| stack | At least two unstacked asset IDs, primary first | stack.read, stack.create |
| stack_primary | Stack target, all member IDs and related new primary | stack.read, stack.update |
| stack_remove | Stack target, all member IDs and related nonprimary member. At least two assets must remain. | stack.read, stack.update |
| unstack | Stack target and all member IDs | stack.read, stack.delete |

## Scope and limits

- Asset operations reject foreign, offline, hidden, locked or unexpectedly trashed items and visible album memberships outside the private owner scope. Album checks cannot establish absence of direct share links. Use an isolated account with no direct shares when this matters.
- Trash requires positive server retention and enabled trash. Only selected IDs are sent, with force disabled. Restore addresses selected IDs only. Paired live photos, stacks and external-library assets are refused for both operations.
- Reprocessing queues server jobs. The receipt acknowledges submission. Check Immich for completion and potential metadata or face changes.
- Renaming or deleting a tag acts globally. Tags with children are refused for those actions. Deleting a leaf removes its assignments across the account. Tag and person changes have account-wide consequences beyond a particular album.
- Person changes reject records reporting sharing or linked people. Immich merges use the first defined name and birth date in order. Merging can be irreversible and v4 may propagate merges across user clusters. Keep this action disabled on shared installations. The receipt checks bulk acknowledgements and the first person record. It cannot reconstruct or audit every face assignment.
- The adapter verifies changed fields, tag memberships, stack membership, or trash state through fresh reads. Results exclude names, captions, coordinates, dates and provider error messages. Tests use generated HTTP responses only.

## Reviewed batches

Explicitly add `metadata_batch` alongside the allowed individual actions in the existing writer profile. For example, `actions = ["metadata_batch", "favorite", "rating"]` permits only those two edits in batches. The switch adds no Immich grants. Each edit needs its individual grants. Use `operation_actions` to see `batch_actions`.

Call `operation_batch_preview` with `edits`, an ordered list of 2–25 objects. Each has an `action`, a distinct asset UUID in `target`, and the single-edit `value` when needed. Supported actions are favorite, rating, caption, append_caption, archive, unarchive, location, capture_time and shift_seconds. Each asset receives one edit. Group operations, sharing, jobs and trash cannot enter this batch.

Review the numbered changes before calling `operation_execute` with the plan ID. The operator confirms the entire list once in the terminal. The server checks permissions, state and expiry before each step. **Execution is sequential and can partially succeed.** Earlier verified changes remain. The receipt identifies outcomes by position in the preview. An uncertain step may have committed. Reconcile it in Immich before planning anything further. The system performs no automatic retries or rollback. Use `operation_status` for redacted counts if the client loses the receipt.
