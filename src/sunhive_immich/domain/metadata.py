"""Validation shared by reviewed metadata changes and the generated workspace."""

import json
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sunhive_immich.domain.operations import Refused


def boolean(value: str) -> bool:
    if value not in {"true", "false"}:
        raise Refused
    return value == "true"


def label(value: str) -> str:
    if not value.strip() or len(value) > 100 or not value.isprintable():
        raise Refused
    return value.strip()


def tag_name(value: str) -> str:
    if "/" in value:
        raise Refused
    return label(value)


def color(value: str) -> str | None:
    if value == "clear":
        return None
    if not re.fullmatch(r"#?([0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})", value):
        raise Refused
    return "#" + value.removeprefix("#").lower()


def birthday(value: str) -> date | None:
    try:
        return None if value == "clear" else date.fromisoformat(value)
    except ValueError:
        raise Refused from None


def rating(value: str) -> int | None:
    if value not in {"clear", "-1", "1", "2", "3", "4", "5"}:
        raise Refused
    return None if value == "clear" else int(value)


def coordinates(value: str) -> tuple[float, float]:
    try:
        lat, lon = map(float, value.split(","))
    except ValueError:
        raise Refused from None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise Refused
    return lat, lon


def caption(value: str, previous: str = "") -> str:
    text = previous + value
    if len(text) > 512 or any(not c.isprintable() and c not in "\n\t" for c in text):
        raise Refused
    return text


def capture(value: str, previous: datetime | None = None) -> datetime:
    try:
        when = (
            datetime.fromisoformat(value)
            if previous is None
            else previous + timedelta(seconds=int(value))
        )
        if when.utcoffset() is None:
            raise Refused
        return when
    except (OverflowError, ValueError):
        raise Refused from None


def job(value: str) -> str:
    if value not in {
        "refresh-faces",
        "refresh-metadata",
        "regenerate-thumbnail",
        "transcode-video",
    }:
        raise Refused
    return value


def retention(enabled: object, days: object) -> None:
    if enabled is not True or type(days) is not int or days < 1:
        raise Refused


def asset_limit(action: str) -> int:
    if action in {"tag", "untag", "tag_many", "untag_many"}:
        return 1000
    if action == "reprocess":
        return 500
    return 25


def arguments(action: str, *, target: bool, count: int, related: bool, value: str) -> None:
    """Forbid ignored inputs so the reviewed operation has exactly one interpretation."""
    bulk = {"trash", "restore", "reprocess", "merge_people", "stack", "tag_many", "untag_many"}
    needs_ids = bulk | {
        "person_face",
        "reassign_face",
        "tag",
        "untag",
        "unstack",
        "stack_primary",
        "stack_remove",
    }
    required_related = {"stack_primary", "stack_remove", "reassign_face"}
    empty = {
        "person_face",
        "reassign_face",
        "archive",
        "unarchive",
        "trash",
        "restore",
        "merge_people",
        "stack",
        "tag",
        "untag",
        "delete_tag",
        "unstack",
        "stack_primary",
        "stack_remove",
    }
    if (
        target != (action not in bulk | {"create_tag", "tag_paths"})
        or (action != "create_tag" and related != (action in required_related))
        or (action in needs_ids) != (count > 0)
        or (action in {"person_face", "reassign_face"} and count != 1)
        or count > asset_limit(action)
        or (
            action in {"merge_people", "stack", "unstack", "stack_primary", "stack_remove"}
            and count < 2
        )
        or (action in empty and value)
        or len(value)
        > (2048 if action in {"update_metadata", "tag_paths", "tag_many", "untag_many"} else 512)
    ):
        raise Refused


ASSET_FIELDS = frozenset(
    {
        "favorite",
        "rating",
        "caption",
        "append_caption",
        "archive",
        "unarchive",
        "capture_time",
        "shift_seconds",
        "location",
        "timezone",
    }
)


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise Refused
    return fields


def _parse(text: str) -> object:
    try:
        return json.loads(text, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise Refused from None


def changes(value: str) -> dict[str, str]:
    """A compound patch is a nonempty set of existing, non-conflicting edit arguments."""
    fields = _parse(value)
    if not isinstance(fields, dict) or not fields or not fields.keys() <= ASSET_FIELDS:
        raise Refused
    if any(
        pair <= fields.keys()
        for pair in (
            {"archive", "unarchive"},
            {"caption", "append_caption"},
            {"capture_time", "shift_seconds"},
        )
    ):
        raise Refused
    for key, arg in fields.items():
        if not isinstance(arg, str):
            raise Refused
        arguments(key, target=True, count=0, related=False, value=arg)
    return fields


def zone(value: str) -> str:
    try:
        ZoneInfo(value)
        return value
    except (ValueError, ZoneInfoNotFoundError):
        raise Refused from None


def tag_paths(value: str) -> tuple[str, ...]:
    data = _parse(value)
    if (
        not isinstance(data, list)
        or not 1 <= len(data) <= 25
        or any(not isinstance(s, str) for s in data)
    ):
        raise Refused
    paths = tuple("/".join(tag_name(part) for part in path.split("/")) for path in data)
    if len(set(paths)) != len(paths) or sum(p.count("/") + 1 for p in paths) > 25:
        raise Refused
    return paths
