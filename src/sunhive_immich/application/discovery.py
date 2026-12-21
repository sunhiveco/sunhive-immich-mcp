"""Pure projections of a bounded, already authorized selection.

No lookups are permitted here. In particular, a relationship alone cannot grant access
to an asset that is absent from the selection.
"""

from collections import Counter, defaultdict
from datetime import date
from itertools import pairwise
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sunhive_immich.domain.photos import Asset, Label, Unavailable


def _distinct(items: list[Asset]) -> list[Asset]:
    return list({asset.id: asset for asset in items}.values())


def _labels(item: Asset, category: str) -> tuple[Label, ...]:
    if category == "albums":
        return item.albums
    if category == "people":
        return item.people
    return item.tags


def catalog(items: list[Asset], category: str, name: str = "") -> list[dict[str, object]]:
    """List visible relationships and dates. Equal names retain separate identities."""
    if category not in {"albums", "people", "tags"}:
        raise Unavailable
    needle = name.strip().casefold()
    labels: dict[UUID, str] = {}
    members: dict[UUID, list[Asset]] = defaultdict(list)
    for asset in _distinct(items):
        seen: set[UUID] = set()
        for label in _labels(asset, category):
            if label.id in seen:
                continue
            seen.add(label.id)
            if needle not in label.name.casefold() and needle != str(label.id):
                continue
            labels[label.id] = label.name
            members[label.id].append(asset)
    rows: list[dict[str, object]] = []
    for key in sorted(labels, key=lambda k: (labels[k].casefold(), str(k))):
        dates = [a.taken.date() for a in members[key]]
        rows.append(
            {
                "id": str(key),
                "name": labels[key],
                "count": len(dates),
                "asset_ids": [str(a.id) for a in members[key]],
                "earliest": min(dates).isoformat(),
                "latest": max(dates).isoformat(),
            }
        )
    return rows


def _groups(items: list[Asset], *, duplicates: bool) -> list[list[Asset]]:
    members: dict[UUID, list[Asset]] = defaultdict(list)
    for item in items:
        key = item.duplicate if duplicates else item.stack
        if key is not None:
            members[key].append(item)
    return [group for group in members.values() if len(group) > 1]


def _stack_hints(items: list[Asset]) -> dict[str, list[list[str]]]:
    """Report only co-stacked candidates. No filenames or out-of-selection IDs."""
    pairs: list[list[str]] = []
    bursts: list[list[str]] = []
    for group in _groups(items, duplicates=False):
        photos = [a for a in group if a.kind == "IMAGE"]
        raw = [
            a
            for a in photos
            if a.extension in {".dng", ".nef", ".cr2", ".cr3", ".arw", ".orf", ".raf", ".rw2"}
        ]
        jpeg = [a for a in photos if a.extension in {".jpg", ".jpeg"}]
        if len(photos) == 2 and len(raw) == len(jpeg) == 1:
            pairs.append([str(raw[0].id), str(jpeg[0].id)])
        if len(photos) >= 3 and all(a.taken.utcoffset() is not None for a in photos):
            ordered = sorted(photos, key=lambda a: a.taken)
            if all((b.taken - a.taken).total_seconds() <= 1 for a, b in pairwise(ordered)):
                bursts.append([str(a.id) for a in ordered])
    return {"raw_jpeg_candidates": pairs, "burst_candidates": bursts}


def _bytes(asset: Asset) -> int:
    return max(0, asset.size or 0)


def largest(
    items: list[Asset], *, minimum_bytes: int = 0, limit: int = 5
) -> list[dict[str, object]]:
    """Rank known sizes with a deterministic order for equal-size assets."""
    if minimum_bytes < 0 or not 1 <= limit <= 100:
        raise Unavailable
    eligible = (a for a in _distinct(items) if a.size is not None and a.size >= minimum_bytes)
    ranked = sorted(eligible, key=lambda a: (-_bytes(a), str(a.id)))
    return [{"id": str(a.id), "bytes": _bytes(a)} for a in ranked[:limit]]


def activity(
    items: list[Asset], field: str = "taken", timezone: str | None = None
) -> dict[str, object]:
    """Count distinct assets by calendar day using the selected clock."""
    if field not in {"taken", "upload"}:
        raise Unavailable
    days: Counter[str] = Counter()
    missing = 0
    try:
        zone = ZoneInfo(timezone) if timezone else None
        for asset in _distinct(items):
            stamp = asset.taken if field == "taken" else asset.uploaded
            if stamp is None or (zone and stamp.utcoffset() is None):
                missing += 1
                continue
            day = (stamp.astimezone(zone) if zone else stamp).date().isoformat()
            days[day] += 1
    except (ValueError, OverflowError, ZoneInfoNotFoundError):
        raise Unavailable from None
    busiest = max(days.values(), default=0)
    return {
        "date_field": field,
        "timezone": timezone,
        "unknown_dates": missing,
        "earliest": min(days, default=None),
        "latest": max(days, default=None),
        "active_days": len(days),
        "by_day": dict(sorted(days.items())),
        "by_month": dict(sorted(Counter(d[:7] for d in days.elements()).items())),
        "by_year": dict(sorted(Counter(d[:4] for d in days.elements()).items())),
        "busiest_count": busiest,
        "busiest_days": sorted(day for day, count in days.items() if count == busiest),
    }


def summarize(items: list[Asset], on_day: date | None = None) -> dict[str, object]:
    """Aggregate selection-local activity using the supplied capture date offsets.

    Potential savings assume keeping the largest file in each suggested duplicate
    group. Unknown sizes contribute zero. Grouping does not establish file identity.
    """
    assets = _distinct(items)
    ids = {a.id for a in assets}
    known = [a for a in assets if a.size is not None and a.size >= 0]
    duplicates = _groups(assets, duplicates=True)
    memories: list[str] = []
    if on_day is not None:
        for item in assets:
            taken = item.taken.date()
            if taken.year < on_day.year and (taken.month, taken.day) == (on_day.month, on_day.day):
                memories.append(str(item.id))

    return {
        "count": len(assets),
        "images": sum(a.kind == "IMAGE" for a in assets),
        "videos": sum(a.kind == "VIDEO" for a in assets),
        "favorites": sum(a.favorite for a in assets),
        "unfiled": sum(not a.albums for a in assets),
        **activity(assets),
        "cities": dict(Counter(a.city for a in assets if a.city)),
        "countries": dict(Counter(a.country for a in assets if a.country)),
        "folders": dict(Counter(a.folder for a in assets if a.folder)),
        "cameras": dict(Counter(a.model for a in assets if a.model)),
        "known_bytes": sum(map(_bytes, known)),
        "unknown_sizes": len(assets) - len(known),
        "largest": largest(known),
        "duplicate_groups": [[str(a.id) for a in group] for group in duplicates],
        "potential_savings_bytes": sum(
            sum(map(_bytes, group)) - max(map(_bytes, group)) for group in duplicates
        ),
        **_stack_hints(assets),
        "stacks": [[str(a.id) for a in group] for group in _groups(assets, duplicates=False)],
        "live_photos": [
            {"image_id": str(a.id), "video_id": str(a.live_photo)}
            for a in assets
            if a.live_photo in ids and a.live_photo != a.id
        ],
        "memories": memories,
    }
