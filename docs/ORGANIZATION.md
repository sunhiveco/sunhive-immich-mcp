# Organizing generated scenes

These tools operate only on generated rows in one local stdio session. Restarting clears changes, history and approvals. There is no Immich mutation adapter here. Generated metadata can be untrusted text, including captions and names.

1. Call `organization_inspect` for asset IDs and current membership. This view deliberately includes generated scenes in the archive and trash so you can restore them.
2. Call `operation_preview` with an action and explicit asset IDs. Check the complete before and after patches. One batch accepts up to 25 unique IDs and 8 KiB in each direction. A no-op is refused.
3. Call `operation_execute` with the plan ID within two minutes. The person at the controlling terminal must review the changes and type the displayed challenge. No terminal, mismatched response, concurrent review or timeout means denial. Only use a trusted local terminal inaccessible to the model and other writers.
4. Check `operation_status` for the outcome. To reverse a completed batch, call `operation_undo` once within five minutes and submit the new ID to `operation_execute` for fresh approval. Any intervening change to the generated set invalidates the preview or undo.

| Action | Input |
|---|---|
| favorite, hide_person, favorite_person | Use the string `true` or `false`. |
| caption, append_caption | Supply text including any leading space for append. |
| rating, location | Use -1 or 1–5 for rating, decimal latitude and longitude separated by a comma for location, or `clear`. |
| capture_time, shift_seconds | Provide ISO 8601 with time zone or signed whole seconds respectively. |
| archive, unarchive, trash, restore | Omit value. Only restore accepts trashed scenes. |
| stack, unstack | Select at least two unstacked scenes to stack. Select whole stacks to unstack. |
| create_album, tag | Supply a private album name or slash-separated tag name. |
| add_to_album, remove_from_album, untag, assign_person, remove_person | Supply the existing related_id. Removing the last member is refused. |
| rename_album, album_description, album_cover, album_sort | Supply related_id and name, description, member UUID or asc/desc. |
| rename_person, person_birthday | Supply related_id and name or ISO date. Use clear to remove a birthday. |
| delete_album, delete_tag | Supply related_id. Only the relationship is deleted. |

Global changes to a person, album or tag require its related_id and every affected asset ID. This includes hiding and favoriting people. Membership lives on generated rows, so empty collections and standalone people are unsupported. Face regions, sharing, permanent deletion, embedding metadata in original files and reverse geocoding are outside this simulator.

## Ownership and review

The organization domain owns immutable scenes, album, tag and person membership, and edit rules. Select a different album cover before removing the current cover from membership. The application reads through the typed `SceneStore` port and stages only the selected edits. The generated store adapter maps fixture fields, rejects shared or out-of-scope rows including on inspection, and preserves unedited fixture data.

Bootstrap supplies a store, organization use case, operations engine and view to the MCP registration. The engine checks a whole-workspace revision and digest during execution. The store accepts only changes it staged for this session, including the exact inverse for undo. The terminal reviewer checks foreground ownership before and after reading the challenge. Run the demo in a dedicated foreground terminal.
