"""Actions allowed in a generated, single-user workspace."""

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from enum import StrEnum
from uuid import UUID, uuid4

from sunhive_immich.domain.operations import Refused


class Edit(StrEnum):
    FAVORITE = "favorite"
    RATING = "rating"
    CAPTION = "caption"
    APPEND = "append_caption"
    TAKEN = "capture_time"
    SHIFT = "shift_seconds"
    LOCATION = "location"
    ARCHIVE = "archive"
    UNARCHIVE = "unarchive"
    TRASH = "trash"
    RESTORE = "restore"
    CREATE_ALBUM = "create_album"
    ADD_ALBUM = "add_to_album"
    REMOVE_ALBUM = "remove_from_album"
    RENAME_ALBUM = "rename_album"
    DELETE_ALBUM = "delete_album"
    DESCRIPTION = "album_description"
    COVER = "album_cover"
    SORT = "album_sort"
    TAG = "tag"
    UNTAG = "untag"
    DELETE_TAG = "delete_tag"
    STACK = "stack"
    UNSTACK = "unstack"
    PERSON = "rename_person"
    HIDE = "hide_person"
    BIRTHDAY = "person_birthday"
    PERSON_FAVORITE = "favorite_person"
    ASSIGN = "assign_person"
    UNASSIGN = "remove_person"


def _bool(value: str) -> bool:
    if value not in {"true", "false"}:
        raise Refused
    return value == "true"


def _label(value: str) -> str:
    if not value.strip() or len(value) > 100 or not value.isprintable():
        raise Refused
    return value.strip()


@dataclass(frozen=True, slots=True)
class Album:
    id: UUID
    name: str
    description: str | None = None
    order: str | None = None
    cover: UUID | None = None


@dataclass(frozen=True, slots=True)
class Person:
    id: UUID
    name: str
    hidden: bool
    favorite: bool | None = None
    birthday: date | None = None


@dataclass(frozen=True, slots=True)
class Tag:
    id: UUID
    name: str


Relation = Album | Person | Tag


@dataclass(frozen=True, slots=True)
class Scene:
    id: UUID
    favorite: bool
    archived: bool
    trashed: bool
    taken: datetime
    caption: str
    rating: int | None
    location: tuple[float, float] | None
    stack: UUID | None
    memberships: tuple[Relation, ...]

    def __post_init__(self) -> None:
        if (
            not self.id.int
            or self.taken.utcoffset() is None
            or len(self.caption) > 512
            or self.rating not in (None, -1, 1, 2, 3, 4, 5)
            or len({m.id for m in self.memberships}) != len(self.memberships)
        ):
            raise Refused
        if self.location is not None:
            lat, lon = self.location
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise Refused

    def edit(self, action: Edit, value: str) -> "Scene":
        match action:
            case Edit.FAVORITE:
                return replace(self, favorite=_bool(value))
            case Edit.RATING:
                if value not in {"clear", "-1", "1", "2", "3", "4", "5"}:
                    raise Refused
                return replace(self, rating=None if value == "clear" else int(value))
            case Edit.CAPTION | Edit.APPEND:
                return replace(
                    self, caption=(self.caption if action == Edit.APPEND else "") + value
                )
            case Edit.LOCATION:
                if value == "clear":
                    return replace(self, location=None)
                lat, lon = map(float, value.split(","))
                return replace(self, location=(lat, lon))
            case Edit.TAKEN:
                return replace(self, taken=datetime.fromisoformat(value))
            case Edit.SHIFT:
                return replace(self, taken=self.taken + timedelta(seconds=int(value)))
            case Edit.ARCHIVE | Edit.UNARCHIVE:
                return replace(self, archived=action == Edit.ARCHIVE)
            case Edit.TRASH | Edit.RESTORE:
                return replace(self, trashed=action == Edit.TRASH)
            case _:
                raise Refused


def _modify(item: Relation, action: Edit, value: str, members: set[UUID]) -> Relation:
    if isinstance(item, Album):
        if action == Edit.RENAME_ALBUM:
            return replace(item, name=_label(value))
        if action == Edit.DESCRIPTION:
            return replace(item, description=value)
        if action == Edit.SORT and value in {"asc", "desc"}:
            return replace(item, order=value)
        if action == Edit.COVER and UUID(value) in members:
            return replace(item, cover=UUID(value))
    if isinstance(item, Person):
        if action == Edit.PERSON:
            return replace(item, name=_label(value))
        if action == Edit.HIDE:
            return replace(item, hidden=_bool(value))
        if action == Edit.PERSON_FAVORITE:
            return replace(item, favorite=_bool(value))
        if action == Edit.BIRTHDAY:
            return replace(item, birthday=None if value == "clear" else date.fromisoformat(value))
    raise Refused


_ALBUMS = {
    Edit.CREATE_ALBUM,
    Edit.ADD_ALBUM,
    Edit.REMOVE_ALBUM,
    Edit.DELETE_ALBUM,
    Edit.RENAME_ALBUM,
    Edit.DESCRIPTION,
    Edit.COVER,
    Edit.SORT,
}
_TAGS = {Edit.TAG, Edit.UNTAG, Edit.DELETE_TAG}
_PEOPLE = {Edit.ASSIGN, Edit.UNASSIGN, Edit.PERSON, Edit.HIDE, Edit.BIRTHDAY, Edit.PERSON_FAVORITE}


def _change_memberships(
    scenes: tuple[Scene, ...],
    selected: tuple[Scene, ...],
    action: Edit,
    value: str,
    related: UUID | None,
) -> tuple[Scene, ...]:
    kind = Album if action in _ALBUMS else Tag if action in _TAGS else Person
    all_items = [m for s in scenes for m in s.memberships if isinstance(m, kind)]
    item: Relation | None = next((m for m in all_items if m.id == related), None)
    if action == Edit.CREATE_ALBUM:
        item = Album(uuid4(), _label(value))
    elif action == Edit.TAG and related is None:
        name = "/".join(_label(s) for s in _label(value).split("/"))
        item = next((m for m in all_items if m.name == name), Tag(uuid4(), name))
    if item is None or any(m.id == item.id and m != item for m in all_items):
        raise Refused
    ids = {s.id for s in selected}
    members = {s.id for s in scenes if item in s.memberships}
    if action in {Edit.CREATE_ALBUM, Edit.ADD_ALBUM, Edit.TAG, Edit.ASSIGN}:
        return tuple(
            s if s.id in members else replace(s, memberships=(*s.memberships, item))
            for s in selected
        )
    if action in {Edit.REMOVE_ALBUM, Edit.UNTAG, Edit.UNASSIGN}:
        if not ids < members or (isinstance(item, Album) and item.cover in ids):
            raise Refused
    elif ids != members:
        raise Refused
    remove = action in {
        Edit.REMOVE_ALBUM,
        Edit.DELETE_ALBUM,
        Edit.UNTAG,
        Edit.DELETE_TAG,
        Edit.UNASSIGN,
    }
    if remove:
        return tuple(
            replace(s, memberships=tuple(m for m in s.memberships if m != item)) for s in selected
        )
    replacement = _modify(item, action, value, members)
    return tuple(
        replace(s, memberships=tuple(replacement if m == item else m for m in s.memberships))
        for s in selected
    )


def organize(
    scenes: tuple[Scene, ...], action: Edit, ids: tuple[UUID, ...], value: str, related: UUID | None
) -> tuple[Scene, ...]:
    """Return only selected scenes, preserving order. Global changes require complete membership."""
    requested = set(ids)
    if not 1 <= len(ids) <= 25 or len(requested) != len(ids) or len(value) > 512:
        raise Refused
    selected = tuple(s for s in scenes if s.id in requested)
    if len(selected) != len(ids) or any(s.trashed != (action == Edit.RESTORE) for s in selected):
        raise Refused
    try:
        if action in {Edit.STACK, Edit.UNSTACK}:
            if action == Edit.STACK and (len(ids) < 2 or any(s.stack for s in selected)):
                raise Refused
            stacks = {s.stack for s in selected if s.stack}
            if any(s.id not in requested and s.stack in stacks for s in scenes):
                raise Refused
            stack = uuid4() if action == Edit.STACK else None
            return tuple(replace(s, stack=stack) for s in selected)
        if action in _ALBUMS | _TAGS | _PEOPLE:
            return _change_memberships(scenes, selected, action, value, related)
        return tuple(s.edit(action, value) for s in selected)
    except (ValueError, OverflowError):
        raise Refused from None
