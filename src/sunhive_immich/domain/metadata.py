"""Validation shared by reviewed metadata changes and the generated workspace."""

import re
from datetime import date, datetime, timedelta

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


def arguments(action: str, *, target: bool, count: int, related: bool, value: str) -> None:
    """Forbid ignored inputs so the reviewed operation has exactly one interpretation."""
    bulk = {"trash", "restore", "reprocess", "merge_people", "stack"}
    needs_ids = bulk | {"tag", "untag", "unstack", "stack_primary", "stack_remove"}
    required_related = {"stack_primary", "stack_remove"}
    empty = {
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
        target != (action not in bulk | {"create_tag"})
        or (action != "create_tag" and related != (action in required_related))
        or (action in needs_ids) != (count > 0)
        or count > 25
        or (
            action in {"merge_people", "stack", "unstack", "stack_primary", "stack_remove"}
            and count < 2
        )
        or (action in empty and value)
        or len(value) > 512
    ):
        raise Refused
