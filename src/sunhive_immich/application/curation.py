"""Bounded analysis. Numbered recommendations refer only to this session's sheet."""

import asyncio
from collections import Counter, defaultdict
from collections.abc import Callable
from itertools import combinations
from typing import cast

from sunhive_immich.application.browse import Browse
from sunhive_immich.application.discovery import summarize
from sunhive_immich.domain.curation import Frame, Sample, events, highlights
from sunhive_immich.domain.photos import Asset, Unavailable


def details(items: list[Asset], number: int) -> dict[str, object]:
    if not 1 <= number <= len(items):
        raise Unavailable
    asset = items[number - 1]
    return {
        "number": number,
        "id": str(asset.id),
        "type": asset.kind,
        "taken": asset.taken.isoformat(),
        "favorite": asset.favorite,
        "rating": asset.rating,
        "city": asset.city,
        "country": asset.country,
        "camera": asset.model,
        "make": asset.make,
        "lens": asset.lens,
        "bytes": asset.size,
        "extension": asset.extension,
        "relations": {
            key: {
                "items": [{"id": str(label.id), "name": label.name} for label in group[:50]],
                "truncated": len(group) > 50,
            }
            for key, group in (
                ("albums", asset.albums),
                ("people", asset.people),
                ("tags", asset.tags),
            )
        },
    }


def statistics(items: list[Asset], group_by: str) -> dict[str, object]:
    groups: dict[str | None, list[int]] = defaultdict(list)
    for number, asset in enumerate(items, 1):
        date = asset.taken.date().isoformat()
        key = {
            "year": date[:4],
            "month": date[:7],
            "day": date,
            "hour": asset.taken.strftime("%H"),
            "city": asset.city,
            "country": asset.country,
            "folder": asset.folder,
            "camera": asset.model,
            "lens": asset.lens,
            "kind": asset.kind,
        }[group_by]
        groups[key].append(number)
    rows = []
    for label, numbers in groups.items():
        sizes = [items[n - 1].size for n in numbers]
        known = [s for s in sizes if s is not None and s >= 0]
        rows.append(
            {
                "label": label,
                "count": len(numbers),
                "numbers": numbers,
                "known_bytes": sum(known),
                "unknown_sizes": len(numbers) - len(known),
            }
        )
    return {"scope": "sheet", "group_by": group_by, "groups": rows}


def plan_events(items: list[Asset], gap_hours: int) -> dict[str, object]:
    result = []
    for numbers in events(items, gap_hours):
        group = [items[n - 1] for n in numbers]
        cities = Counter(a.city for a in group if a.city)
        tags = Counter(label.name for a in group for label in a.tags)
        start = group[0].taken
        title = start.date().isoformat()
        if cities:
            title += " · " + cities.most_common(1)[0][0]
        result.append(
            {
                "suggested_title": title,
                "numbers": numbers,
                "start": start.isoformat(),
                "end": group[-1].taken.isoformat(),
                "suggested_labels": [name for name, _ in tags.most_common(5)],
            }
        )
    return {"scope": "sheet", "gap_hours": gap_hours, "events": result, "writes": False}


async def analyze(browse: Browse, sheet: str, measure: Callable[[bytes], Sample]) -> list[Frame]:
    items = await browse.selection(sheet)
    frames = []
    for number, asset in enumerate(items, 1):
        if asset.kind == "IMAGE":
            jpeg = await browse.image(sheet, number, thumbnail=True)
            sample = await asyncio.to_thread(measure, jpeg)
            frames.append(Frame(number, asset, sample))
    if await browse.selection(sheet) != items:
        raise Unavailable
    return frames


def compare(frames: list[Frame]) -> dict[str, object]:
    exact: dict[bytes, list[int]] = defaultdict(list)
    for frame in frames:
        exact[frame.sample.digest].append(frame.number)
    pairs = []
    for a, b in combinations(frames, 2):
        if a.sample.digest != b.sample.digest and a.sample.similar(b.sample):
            pairs.append(
                {
                    "numbers": [a.number, b.number],
                    "rgb_distance": round(a.sample.distance(b.sample), 2),
                }
            )
    info = summarize([f.asset for f in frames])
    lookup = {str(f.asset.id): f for f in frames}
    bursts = []
    for ids in cast(list[list[str]], info["burst_candidates"]):
        group = [lookup[key] for key in ids]
        best, reasons = highlights(group, 1)[0]
        bursts.append(
            {"numbers": [f.number for f in group], "suggested": best.number, "reasons": reasons}
        )
    return {
        "scope": "sheet images, rendered SDR thumbnails only",
        "measurements": [
            {
                "number": f.number,
                "sharpness": f.sample.sharpness,
                "mean_luma": f.sample.brightness,
                "clipped_fraction": f.sample.clipped,
            }
            for f in frames
        ],
        "identical_thumbnail_bytes": [g for g in exact.values() if len(g) > 1],
        "near_thumbnail_pairs": pairs,
        "immich_candidates": [
            [lookup[k].number for k in group]
            for group in cast(list[list[str]], info["duplicate_groups"])
        ],
        "bursts": bursts,
        "originals_verified": False,
    }


def recommend(frames: list[Frame], limit: int, *, per_page: int | None = None) -> dict[str, object]:
    picks = highlights(frames, limit)
    result: dict[str, object] = {
        "scope": "sheet images, rendered SDR thumbnails only",
        "highlights": [{"number": f.number, "reasons": reasons} for f, reasons in picks],
        "writes": False,
    }
    if per_page is not None:
        if not 1 <= per_page <= 6:
            raise Unavailable
        ordered = sorted((f for f, _ in picks), key=lambda f: (f.asset.taken, f.number))
        result["cover"] = picks[0][0].number if picks else None
        result["pages"] = [
            {"page": i // per_page + 1, "numbers": [f.number for f in ordered[i : i + per_page]]}
            for i in range(0, len(ordered), per_page)
        ]
    return result
