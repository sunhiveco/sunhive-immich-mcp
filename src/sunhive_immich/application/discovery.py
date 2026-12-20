"""Pure projections of a bounded, already authorized selection.

No lookups are permitted here. In particular, a relationship alone cannot grant access
to an asset that is absent from the selection.
"""

from collections import Counter, defaultdict
from datetime import date
from uuid import UUID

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


def _bytes(asset: Asset) -> int:
    return max(0, asset.size or 0)


def summarize(items: list[Asset], on_day: date | None = None) -> dict[str, object]:
    """Aggregate selection-local activity using the supplied capture date offsets.

    Potential savings assume keeping the largest file in each suggested duplicate
    group. Unknown sizes contribute zero. Grouping does not establish file identity.
    """
    assets = _distinct(items)
    ids = {a.id for a in assets}
    days = Counter(a.taken.date().isoformat() for a in assets)
    known = [a for a in assets if a.size is not None and a.size >= 0]
    largest = sorted(known, key=lambda a: (-_bytes(a), str(a.id)))[:5]
    duplicates = _groups(assets, duplicates=True)
    busiest = max(days.values(), default=0)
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
        "active_days": len(days),
        "by_day": dict(sorted(days.items())),
        "by_month": dict(Counter(day[:7] for day in days.elements())),
        "by_year": dict(Counter(day[:4] for day in days.elements())),
        "busiest_days": sorted(day for day, count in days.items() if count == busiest),
        "cities": dict(Counter(a.city for a in assets if a.city)),
        "countries": dict(Counter(a.country for a in assets if a.country)),
        "folders": dict(Counter(a.folder for a in assets if a.folder)),
        "cameras": dict(Counter(a.model for a in assets if a.model)),
        "known_bytes": sum(map(_bytes, known)),
        "unknown_sizes": len(assets) - len(known),
        "largest": [{"id": str(a.id), "bytes": _bytes(a)} for a in largest],
        "duplicate_groups": [[str(a.id) for a in group] for group in duplicates],
        "potential_savings_bytes": sum(
            sum(map(_bytes, group)) - max(map(_bytes, group)) for group in duplicates
        ),
        "stacks": [[str(a.id) for a in group] for group in _groups(assets, duplicates=False)],
        "live_photos": [
            {"image_id": str(a.id), "video_id": str(a.live_photo)}
            for a in assets
            if a.live_photo in ids and a.live_photo != a.id
        ],
        "memories": memories,
    }
