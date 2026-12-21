"""Resolve account report references through the same authorization path as search."""

import asyncio
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict
from datetime import date
from uuid import UUID

from sunhive_immich.application.browse import Browse
from sunhive_immich.domain.photos import Asset, Query, Unavailable
from sunhive_immich.ports.catalog import Catalog
from sunhive_immich.ports.reports import Group, Reports


class LibraryReports:
    def __init__(self, current: Callable[[], Browse], source: Reports, catalog: Catalog):
        self.current = current
        self.source = source
        self.catalog = catalog

    async def counts(self, q: Query, group_by: str, year: int | None) -> dict[str, object]:
        if q.visibility not in self.current().scope.visibility:
            raise Unavailable
        if group_by == "total":
            return {"count": await self.source.total(q), "scope": "server index"}
        # Buckets only support one label per category. Never drop a predicate.
        if (
            group_by not in {"year", "month"}
            or any(len(ids) > 1 for ids in (q.albums, q.people, q.tags))
            or q
            != Query(
                people=q.people,
                albums=q.albums,
                tags=q.tags,
                visibility=q.visibility,
                favorites=q.favorites,
                limit=q.limit,
            )
        ):
            raise Unavailable
        months = await self.source.timeline(
            person=next(iter(q.people), None),
            album=next(iter(q.albums), None),
            tag=next(iter(q.tags), None),
            favorites=q.favorites,
            visibility=q.visibility,
        )
        totals: Counter[str] = Counter()
        for day, count in months.items():
            if year is None or year == day.year:
                totals[day.isoformat()[: 4 if group_by == "year" else 7]] += count
        return {
            "count": sum(totals.values()),
            "groups": dict(sorted(totals.items())),
            "scope": "server timeline",
        }

    async def private(self, uid: UUID, ocr: bool, metadata: bool) -> dict[str, object]:
        browse = self.current()
        item = await browse.require_asset(uid)
        result = asdict(await self.source.private(uid, ocr=ocr, metadata=metadata))
        if item.live_photo:
            video = await browse.require_asset(item.live_photo)
            if video.kind != "VIDEO":
                raise Unavailable
            result["video_id"] = str(video.id)
        if await browse.require_asset(uid) != item:
            raise Unavailable
        for key in ("albums", "people", "tags"):
            result[key] = [asdict(v) for v in getattr(item, key)]
        return result

    async def face(self, uid: UUID) -> bytes:
        before = await self.catalog.catalog("people", uid=uid)
        if len(before.items) != 1 or before.items[0].id != uid or before.items[0].hidden:
            raise Unavailable
        raw = await self.source.face(uid)
        data = await asyncio.to_thread(
            self.current().renderer.render, [raw], sheet=False, thumbnail=True
        )
        if before != await self.catalog.catalog("people", uid=uid):
            raise Unavailable
        return data

    async def memories(self, on_day: date, page: int, limit: int) -> list[dict[str, object]]:
        groups = await self.source.memories(on_day, page)
        return [
            {"id": str(g.id), "selection": await self.current().lookup(g.members[:limit])}
            for g in groups
            if g.members
        ]

    async def groups(
        self, *, duplicates: bool, asset: UUID | None, limit: int, sort: str, offset: int
    ) -> dict[str, object]:
        stack = None
        if asset:
            stack = (await self.current().require_asset(asset)).stack
            if not stack or duplicates:
                raise Unavailable
        groups = await self.source.groups(duplicates=duplicates, stack=stack)
        selected = groups[offset : offset + limit]
        if asset and (len(selected) != 1 or asset not in selected[0].members):
            raise Unavailable
        rows = []
        for group in selected:
            if (
                not group.members
                or len(set(group.members)) != len(group.members)
                or not set(group.keep) <= set(group.members)
            ):
                raise Unavailable
            items = [await self.current().require_asset(uid) for uid in group.members]
            if any((a.duplicate if duplicates else a.stack) != group.id for a in items):
                raise Unavailable
            rows.append(_describe(group, items, duplicates))
        rows.sort(key=lambda r: int(str(r[sort])), reverse=True)
        return {
            "groups": rows,
            "more": offset + len(selected) < len(groups),
            "order_scope": "returned page",
        }


def _describe(
    group: Group, items: list[Asset], duplicates: bool
) -> dict[str, int | list[str] | list[dict[str, object]] | str]:
    keep = group.keep or (max(items, key=lambda a: a.size or 0).id,)
    details: list[dict[str, object]] = [
        {
            "id": str(a.id),
            "bytes": a.size,
            "width": a.width,
            "height": a.height,
            "taken": a.taken.isoformat(),
        }
        for a in items
    ]
    return {
        "id": str(group.id),
        "copies": len(items),
        "members": details,
        "keep": list(map(str, keep)),
        "wasted": sum(max(0, a.size or 0) for a in items if a.id not in keep) if duplicates else 0,
    }
