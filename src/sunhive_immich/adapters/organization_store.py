"""Generated scene mapping and conditional writes. This adapter has no transport."""

import hashlib
import json
from collections import OrderedDict
from copy import deepcopy
from datetime import date, datetime
from typing import Any
from uuid import UUID

from sunhive_immich.domain.operations import Action, Actor, Change, Refused, State, Step
from sunhive_immich.domain.organization import Album, Person, Relation, Scene, Tag

Row = dict[str, Any]


def _encode(data: object) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _scene(row: Row, owner: UUID) -> Scene:
    if (
        row["ownerId"] != str(owner)
        or row["isOffline"] is not False
        or any(type(row[k]) is not bool for k in ("isFavorite", "isTrashed", "isArchived"))
        or row["visibility"] != ("archive" if row["isArchived"] else "timeline")
    ):
        raise Refused
    groups: list[Relation] = []
    for a in row["albums"]:
        if a["shared"] is not False or a["hasSharedLink"] is not False:
            raise Refused
        groups.append(
            Album(
                UUID(a["id"]),
                a["albumName"],
                a.get("description"),
                a.get("order"),
                UUID(a["thumbnail"]) if a.get("thumbnail") else None,
            )
        )
    for p in row["people"]:
        if p["sharedBy"] != []:
            raise Refused
        groups.append(
            Person(
                UUID(p["id"]),
                p["name"],
                p["isHidden"],
                p.get("isFavorite"),
                date.fromisoformat(p["birthDate"]) if p.get("birthDate") else None,
            )
        )
    groups.extend(Tag(UUID(t["id"]), t["name"]) for t in row["tags"])
    exif = row["exifInfo"]
    coords = (
        (exif["latitude"], exif["longitude"]) if "latitude" in exif or "longitude" in exif else None
    )
    return Scene(
        UUID(row["id"]),
        row["isFavorite"],
        row["isArchived"],
        row["isTrashed"],
        datetime.fromisoformat(row["fileCreatedAt"]),
        exif["description"],
        exif["rating"],
        coords,
        UUID(row["stack"]["id"]) if row["stack"] else None,
        tuple(groups),
    )


def _fields(scene: Scene) -> Row:
    albums = []
    people = []
    tags = []
    for group in scene.memberships:
        if isinstance(group, Album):
            album: Row = dict(
                id=str(group.id), albumName=group.name, shared=False, hasSharedLink=False
            )
            if group.description is not None:
                album["description"] = group.description
            if group.order:
                album["order"] = group.order
            if group.cover:
                album["thumbnail"] = str(group.cover)
            albums.append(album)
        elif isinstance(group, Person):
            person: Row = dict(
                id=str(group.id), name=group.name, isHidden=group.hidden, sharedBy=[]
            )
            if group.favorite is not None:
                person["isFavorite"] = group.favorite
            if group.birthday:
                person["birthDate"] = group.birthday.isoformat()
            people.append(person)
        else:
            tags.append(dict(id=str(group.id), name=group.name))
    return dict(
        albums=albums,
        people=people,
        tags=tags,
        stack={"id": str(scene.stack)} if scene.stack else None,
        isArchived=scene.archived,
        visibility="archive" if scene.archived else "timeline",
        isFavorite=scene.favorite,
        isTrashed=scene.trashed,
        fileCreatedAt=scene.taken.isoformat(),
    )


def _patch(row: Row, before: Scene, after: Scene) -> Row:
    current = _fields(before)
    updates = {key: value for key, value in _fields(after).items() if current[key] != value}
    if (before.caption, before.rating, before.location) != (
        after.caption,
        after.rating,
        after.location,
    ):
        exif = dict(row["exifInfo"], description=after.caption, rating=after.rating)
        if after.location is None:
            exif.pop("latitude", None)
            exif.pop("longitude", None)
        else:
            exif["latitude"], exif["longitude"] = after.location
        updates["exifInfo"] = exif
    return updates


class GeneratedStore:
    """One owner, session and event loop. Only this store's staged changes are executable."""

    def __init__(self, rows: list[Row], actor: Actor) -> None:
        self._rows = rows
        self._actor = actor
        self._revision = 0
        self._staged: OrderedDict[int, tuple[Change, State]] = OrderedDict()

    def snapshot(self) -> tuple[Scene, ...]:
        try:
            scenes = tuple(_scene(row, self._actor.owner) for row in self._rows)
            if len({s.id for s in scenes}) != len(scenes):
                raise Refused
            return scenes
        except (KeyError, AttributeError, TypeError, ValueError, OverflowError):
            raise Refused from None

    def view(self) -> list[dict[str, object]]:
        self.snapshot()
        fields = (
            "id",
            "albums",
            "tags",
            "stack",
            "people",
            "exifInfo",
            "fileCreatedAt",
            "isTrashed",
            "isFavorite",
            "isArchived",
        )
        return [{k: deepcopy(row[k]) for k in fields} for row in self._rows]

    def _state(self, inverse: Change) -> State:
        return State(str(self._revision), hashlib.sha256(_encode(self._rows)).hexdigest(), inverse)

    def _remember(self, change: Change, inverse: Change) -> State:
        state = self._state(inverse)
        self._staged[id(change)] = (change, state)
        # Keep bounded authority for pending and undo plans without accepting JSON supplied by callers.
        if len(self._staged) > 128:
            self._staged.popitem(last=False)
        return state

    def stage(self, before: tuple[Scene, ...], updates: tuple[Scene, ...]) -> Change:
        if self.snapshot() != before:
            raise Refused
        selected = {s.id: s for s in updates}
        if len(selected) != len(updates) or not selected.keys() <= {s.id for s in before}:
            raise Refused
        forward = {}
        reverse = {}
        for row, scene in zip(self._rows, before, strict=True):
            if scene.id in selected:
                patch = _patch(row, scene, selected[scene.id])
                if patch:
                    forward[row["id"]] = patch
                    reverse[row["id"]] = {key: row[key] for key in patch}
        if not forward:
            raise Refused
        change = Change(Action.ORGANIZE, self._actor.owner, _encode(forward))
        inverse = Change(Action.ORGANIZE, self._actor.owner, _encode(reverse))
        self._remember(change, inverse)
        return change

    async def inspect(self, actor: Actor, change: Change) -> State:
        record = self._staged.get(id(change))
        if actor != self._actor or record is None or record[0] is not change:
            raise Refused
        self.snapshot()
        inverse = record[1].inverse
        if inverse is None:
            raise Refused
        return self._state(inverse)

    async def apply(self, actor: Actor, step: Step) -> State:
        if (
            await self.inspect(actor, step.change) != step.before
            or self._staged[id(step.change)][1] != step.before
        ):
            raise Refused
        inverse = step.before.inverse
        if inverse is None:
            raise Refused
        patches = json.loads(step.change.arguments)
        updated = [{**r, **patches.get(r["id"], {})} for r in self._rows]
        self._rows[:] = updated
        self._revision += 1
        return self._remember(inverse, step.change)
