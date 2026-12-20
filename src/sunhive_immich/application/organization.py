"""Generate bounded mutations against a copy of synthetic fixture rows."""

import hashlib
import json
from copy import deepcopy
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sunhive_immich.domain.operations import Action, Actor, Change, Refused, State, Step
from sunhive_immich.domain.organization import Edit

Row = dict[str, Any]
Patch = dict[str, Row]


def _encode(data: object) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _bool(value: str) -> bool:
    if value not in {"true", "false"}:
        raise Refused
    return value == "true"


def _label(value: str) -> str:
    if not value.strip() or len(value) > 100 or not value.isprintable():
        raise Refused
    return value.strip()


def _edit(row: Row, action: Edit, value: str) -> None:
    exif = row["exifInfo"]
    match action:
        case Edit.FAVORITE:
            row["isFavorite"] = _bool(value)
        case Edit.RATING:
            if value not in {"clear", "-1", "1", "2", "3", "4", "5"}:
                raise Refused
            exif["rating"] = None if value == "clear" else int(value)
        case Edit.CAPTION | Edit.APPEND:
            caption = (exif["description"] if action == Edit.APPEND else "") + value
            if len(caption) > 512:
                raise Refused
            exif["description"] = caption
        case Edit.LOCATION:
            if value == "clear":
                exif.pop("latitude", None)
                exif.pop("longitude", None)
            else:
                lat, lon = map(float, value.split(","))
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    raise Refused
                exif.update(latitude=lat, longitude=lon)
        case Edit.TAKEN | Edit.SHIFT:
            taken = (
                datetime.fromisoformat(value)
                if action == Edit.TAKEN
                else datetime.fromisoformat(row["fileCreatedAt"]) + timedelta(seconds=int(value))
            )
            if taken.utcoffset() is None:
                raise Refused
            row["fileCreatedAt"] = taken.isoformat()
        case Edit.ARCHIVE | Edit.UNARCHIVE:
            row["isArchived"] = action == Edit.ARCHIVE
            row["visibility"] = "archive" if row["isArchived"] else "timeline"
        case Edit.TRASH | Edit.RESTORE:
            row["isTrashed"] = action == Edit.TRASH
        case _:
            raise Refused


def _relation(
    rows: list[Row], selected: list[Row], action: Edit, value: str, related: UUID | None
) -> None:
    if action in {Edit.STACK, Edit.UNSTACK}:
        if action == Edit.STACK and (len(selected) < 2 or any(r["stack"] for r in selected)):
            raise Refused
        if action == Edit.UNSTACK:
            stacks = {r["stack"]["id"] for r in selected if r["stack"]}
            if any(r not in selected and r["stack"] and r["stack"]["id"] in stacks for r in rows):
                raise Refused
        stack = {"id": str(uuid4())} if action == Edit.STACK else None
        for row in selected:
            row["stack"] = stack
        return
    albums = {
        Edit.CREATE_ALBUM,
        Edit.DELETE_ALBUM,
        Edit.RENAME_ALBUM,
        Edit.ADD_ALBUM,
        Edit.REMOVE_ALBUM,
        Edit.DESCRIPTION,
        Edit.SORT,
        Edit.COVER,
    }
    tags = {Edit.TAG, Edit.UNTAG, Edit.DELETE_TAG}
    people = {
        Edit.ASSIGN,
        Edit.UNASSIGN,
        Edit.PERSON,
        Edit.HIDE,
        Edit.BIRTHDAY,
        Edit.PERSON_FAVORITE,
    }
    if action not in albums | tags | people:
        for row in selected:
            _edit(row, action, value)
        return
    field = "albums" if action in albums else "tags" if action in tags else "people"
    all_items = [item for r in rows for item in r[field]]
    item = next((i for i in all_items if i["id"] == str(related)), None)
    if action == Edit.CREATE_ALBUM:
        item = dict(id=str(uuid4()), albumName=_label(value), shared=False, hasSharedLink=False)
    elif action == Edit.TAG and related is None:
        name = "/".join(_label(s) for s in _label(value).split("/"))
        item = next((i for i in all_items if i["name"] == name), dict(id=str(uuid4()), name=name))
    if item is None:
        raise Refused
    members = [r for r in rows if any(i["id"] == item["id"] for i in r[field])]
    if action in {Edit.CREATE_ALBUM, Edit.ADD_ALBUM, Edit.TAG, Edit.ASSIGN}:
        for row in selected:
            if row not in members:
                row[field].append(deepcopy(item))
        return
    if action in {Edit.REMOVE_ALBUM, Edit.UNTAG, Edit.UNASSIGN}:
        if any(r not in members for r in selected) or len(selected) == len(members):
            raise Refused
    elif {r["id"] for r in selected} != {r["id"] for r in members}:
        # Global relationship changes require the exact affected set.
        raise Refused
    if action in {Edit.REMOVE_ALBUM, Edit.DELETE_ALBUM, Edit.UNTAG, Edit.DELETE_TAG, Edit.UNASSIGN}:
        for row in selected:
            row[field] = [i for i in row[field] if i["id"] != item["id"]]
        return
    for current in all_items:
        if current["id"] != item["id"]:
            continue
        match action:
            case Edit.RENAME_ALBUM:
                current["albumName"] = _label(value)
            case Edit.DESCRIPTION:
                current["description"] = value
            case Edit.SORT:
                if value not in {"asc", "desc"}:
                    raise Refused
                current["order"] = value
            case Edit.COVER:
                if value not in {r["id"] for r in selected}:
                    raise Refused
                current["thumbnail"] = value
            case Edit.PERSON:
                current["name"] = _label(value)
            case Edit.HIDE:
                current["isHidden"] = _bool(value)
            case Edit.PERSON_FAVORITE:
                current["isFavorite"] = _bool(value)
            case Edit.BIRTHDAY:
                current["birthDate"] = (
                    None if value == "clear" else date.fromisoformat(value).isoformat()
                )
            case _:
                raise Refused


class GeneratedStore:
    """An aggregate conditional write. One revision protects the entire generated scene set."""

    def __init__(self, rows: list[Row], actor: Actor) -> None:
        self.rows = rows
        self.actor = actor
        self.revision = 0

    def _rows(self) -> dict[str, Row]:
        current = {r["id"]: r for r in self.rows}
        if len(current) != len(self.rows) or any(
            r["ownerId"] != str(self.actor.owner)
            or r["isOffline"]
            or r["visibility"] not in {"timeline", "archive"}
            for r in self.rows
        ):
            raise Refused
        return current

    def propose(
        self, action: Edit, ids: list[UUID], value: str = "", related: UUID | None = None
    ) -> Change:
        if not 1 <= len(ids) <= 25 or len(set(ids)) != len(ids) or len(value) > 512:
            raise Refused
        current = self._rows()
        updated = deepcopy(current)
        try:
            selected = [updated[str(uid)] for uid in ids]
            if any(r["isTrashed"] != (action == Edit.RESTORE) for r in selected):
                raise Refused
            _relation(list(updated.values()), selected, action, value, related)
        except (KeyError, ValueError, OverflowError):
            raise Refused from None
        patches = {
            uid: {k: v for k, v in r.items() if v != current[uid][k]}
            for uid, r in updated.items()
            if current[uid] != r
        }
        if not patches:
            raise Refused
        return Change(Action.ORGANIZE, self.actor.owner, _encode(patches))

    async def inspect(self, actor: Actor, change: Change) -> State:
        if actor != self.actor or change.action != Action.ORGANIZE or change.target != actor.owner:
            raise Refused
        current = self._rows()
        edits: Patch = json.loads(change.arguments)
        fields = {
            "albums",
            "tags",
            "stack",
            "people",
            "exifInfo",
            "fileCreatedAt",
            "isTrashed",
            "isFavorite",
            "isArchived",
            "visibility",
        }
        if not edits or any(
            uid not in current or not patch or not set(patch) <= fields
            for uid, patch in edits.items()
        ):
            raise Refused
        before = {uid: {key: current[uid][key] for key in patch} for uid, patch in edits.items()}
        inverse = Change(Action.ORGANIZE, actor.owner, _encode(before))
        digest = hashlib.sha256(_encode(self.rows)).hexdigest()
        return State(str(self.revision), digest, inverse)

    async def apply(self, actor: Actor, step: Step) -> State:
        if await self.inspect(actor, step.change) != step.before:
            raise Refused
        edits: Patch = json.loads(step.change.arguments)
        after = [{**row, **edits.get(row["id"], {})} for row in self.rows]
        self.rows[:] = after
        self.revision += 1
        # Inverse of the undo is the original requested patch.
        assert step.before.inverse is not None
        return await self.inspect(actor, step.before.inverse)
