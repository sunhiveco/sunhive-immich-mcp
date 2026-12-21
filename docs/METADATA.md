# Reviewed Immich v4 metadata operations

The opt-in writer uses `Metadata` for the actions below. The generated workbench has a separate in-memory store. No example requires real media. Enable only the named actions you intend to review.

The writer checks identity and grants, obtains human approval, and repeats inspection before sending one request. The adapter fingerprints the request and its inputs, including asset and visible album state. Caption append and time shifts use the values calculated during that inspection. Grant changes, stale data, missing mandatory inputs and ambiguous scope prevent execution. A rejected or incomplete response after dispatch is uncertain. Check the account before trying again. There is no remote undo guarantee or server-side conditional write. A concurrent edit can still race the last read.

## Action inputs

Use UUIDv4 IDs. Supply the listed arguments only. The `asset_ids` argument accepts distinct IDs in order. The maximum is 1,000 assets for tag, untag, tag_many and untag_many, 500 for reprocess, and 25 for other metadata group actions. These limits apply to one reviewed operation. The separate per-asset edit batch limit stays at 25. Large lists still require ownership and album checks on every item. Use smaller lists if review or reinspection exhausts the approval window. Asset actions require `asset.read` and `album.read` in addition to the grants below.

| Action | Arguments | Additional grants |
|---|---|---|
| favorite | Asset target and value true or false | asset.update |
| rating | Asset target and -1, 1–5 or clear | asset.update |
| caption, append_caption | Asset target and text, up to 512 resulting characters. Empty caption clears the description. | asset.update |
| update_metadata | Asset target and a JSON object of allowed action strings | asset.update |
| timezone | Asset target and IANA timezone such as America/Chicago | asset.update |
| archive, unarchive | Asset target | asset.update |
| location | Asset target and decimal latitude,longitude. v4 requires numeric coordinates. | asset.update |
| capture_time, shift_seconds | Asset target and ISO timestamp with offset at millisecond precision or signed seconds | asset.update |
| trash, restore | Asset IDs | asset.delete |
| reprocess | Asset IDs and refresh-faces, refresh-metadata, regenerate-thumbnail or transcode-video | job.create |
| create_tag | Name without a slash and optional related parent tag | tag.read, tag.create |
| tag_paths | JSON list of hierarchical tag names | tag.read, tag.create |
| tag_many, untag_many | Asset IDs and a JSON list of existing tag paths | tag.read, tag.asset |
| rename_tag, tag_color | Tag target and name or hexadecimal color. Use clear to reset color. | tag.read, tag.update |
| delete_tag | Leaf tag target | tag.read, tag.delete |
| tag, untag | Tag target and asset IDs | tag.read, tag.asset |
| rename_person, person_birthday, person_color | Person target and name, ISO date or hexadecimal color. An empty name clears it. Use clear for date or color. | person.read, person.update |
| hide_person, favorite_person | Person target and true or false | person.read, person.update |
| person_face | Person target and one asset ID with an unambiguous face | person.read, person.update, face.read |
| reassign_face | Destination person target, source person in related_id and one asset ID | person.read, person.reassign, face.read |
| merge_people | Ordered person IDs, at least two | person.read, person.merge, person.statistics |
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

Call `operation_batch_preview` with `edits`, an ordered list of 2–25 objects by default, configurable up to 200 through `batch_limit`. Each has an `action`, a distinct asset UUID in `target`, and the single-edit `value` when needed. Supported actions are favorite, rating, caption, append_caption, archive, unarchive, location, capture_time, shift_seconds, timezone and update_metadata. Each asset receives one edit. Group operations, sharing, jobs and trash cannot enter this batch.

Review the numbered changes before calling `operation_execute` with the plan ID. The operator confirms the entire list once in the terminal. The server checks permissions, state and expiry before each step. **Execution is sequential and can partially succeed.** Earlier verified changes remain. The receipt identifies outcomes by position in the preview. An uncertain step may have committed. Reconcile it in Immich before planning anything further. The system performs no automatic retries or rollback. Use `operation_status` for redacted counts if the client loses the receipt.

## Combining fields and restoring previous values

Enable `update_metadata` plus each allowed asset action. Supply the target asset and a JSON object encoded as the value string, for example `{"favorite":"true","caption":"On the trail","rating":"5"}`. Each value uses the corresponding single-field format. Archive or unarchive takes an empty string. Repeated keys, conflicting operations, disabled actions and unknown fields fail before dispatch. Timezone updates use the v4 bulk route restricted to one ID. Readback verifies every field. The pinned v4.0.0 API requires numeric latitude and longitude and does not document coordinate removal.

Add `metadata_undo` only when keeping short-lived prior values in session memory is appropriate. The operation preview reports whether all steps qualify. Favorite, rating, caption, append, archive, unarchive and previously set numeric coordinates can qualify. Enable the reverse action too, such as caption for append or unarchive for archive. Changes to capture time and timezone can qualify when the prior value and reverse action are available. Unknown prior values, no-ops and nonmetadata operations have no automatic inverse.

After a wholly verified plan, call `operation_undo` with the completed plan ID once within five minutes. Submit the resulting new plan ID to `operation_execute` and review exact prior values on the local terminal. The client receives target IDs and action names for this preview. The server compares current metadata and access against verified post-write state. Changed state, eviction or session end can prevent undo. Inverse steps run in reverse order, can stop partway and cannot be undone again.

## Hierarchies, face choices and jobs

Supply `["Travel/Alps","Family"]` as the value string to `tag_paths`. This requests creation of missing hierarchy segments. Review a separate `tag_many` or `untag_many` operation with asset IDs and existing paths. Each requested assignment must be absent for adding and present for removing. Verification checks all assignments. Paths must be unique and total at most 25 segments.

Before a nonempty rename, the adapter scans up to 2,000 visible directory entries without sending the proposed name in a URL. It rejects another person's matching name after whitespace trimming, Unicode normalization and case folding. It also rejects incomplete or repeated pages. Hidden people and concurrent renames can still produce duplicates.

Face edits require an owned timeline image and visible unshared people. The source must have exactly one matching face in the asset. Reassignment refuses an existing destination face. Readback checks that the same face ID is assigned to the destination. Immich acknowledges representative selection without returning the chosen source asset ID. Thumbnail regeneration can be asynchronous. Merges also check survivor asset counts against the possible union of source assets.

Job receipts confirm submission only. Immich v4 returns no per-asset job ID. Inspect processing status separately before relying on generated thumbnails or refreshed metadata.
