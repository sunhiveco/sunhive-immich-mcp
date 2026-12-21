"""Owner-scoped reports. Every projection works only on the same authorized scan."""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sunhive_immich.application.browse import Browse
from sunhive_immich.application.discovery import activity, catalog, largest, summarize
from sunhive_immich.domain.photos import Asset, Query, Unavailable


@dataclass(slots=True)
class Insights:
    items: list[Asset]
    complete: bool
    full_folders: bool = False
    continuation: str | None = None
    resumed: bool = False

    @classmethod
    async def read(
        cls, browse: Browse, query: Query, pages: int, after: str | None = None
    ) -> "Insights":
        items, handle = await browse.scan_window(query, pages, after)
        return cls(
            items,
            handle is None and after is None,
            browse.scope.full_folders,
            handle,
            after is not None,
        )

    def _coverage(self) -> dict[str, object]:
        report: dict[str, object] = {
            "scope": "authorized matches",
            "scanned": len(self.items),
            "complete": self.complete,
            "after": self.continuation,
            "resumed": self.resumed,
        }
        if not self.complete:
            report["reason"] = (
                "Only this window is included. Use after when present to continue with identical filters."
            )
        return report

    def overview(
        self, on_day: date | None = None, include_lists: bool = False
    ) -> dict[str, object]:
        report = summarize(self.items, on_day)
        if include_lists:
            report["lists"] = {
                category: self.lookup(category, "") for category in ("albums", "people", "tags")
            }
        return {
            **self._coverage(),
            **report,
            "country_count": len({a.country for a in self.items if a.country}),
            "on_day": on_day.isoformat() if on_day else None,
            "uploads": activity(self.items, "upload"),
            "states": dict(Counter(a.state for a in self.items if a.state)),
            "albums": len({label.id for a in self.items for label in a.albums}),
            "people": len({label.id for a in self.items for label in a.people}),
            "tags": len({label.id for a in self.items for label in a.tags}),
            "archived": sum(a.archived for a in self.items),
            "hidden": sum(a.visibility == "hidden" for a in self.items),
            "rated": sum(a.rating is not None for a in self.items),
            "bytes_by_type": {
                kind: sum(
                    a.size
                    for a in self.items
                    if a.kind == kind and a.size is not None and a.size >= 0
                )
                for kind in ("IMAGE", "VIDEO")
            },
        }

    @classmethod
    async def ranked(
        cls,
        browse: Browse,
        query: Query,
        pages: int,
        minimum_bytes: int,
        limit: int,
        after: str | None = None,
    ) -> dict[str, object]:
        if not 0 <= minimum_bytes <= 2**53 - 1 or not 1 <= limit <= 100:
            raise Unavailable
        threshold = max(minimum_bytes, query.minimum_bytes or 0)
        semantic = bool(query.text or query.reference)
        # Smart search is relevance-ordered only. Never claim global size ordering for a sample.
        query = replace(
            query,
            minimum_bytes=threshold,
            sort=None if semantic else "desc",
            sort_field="taken" if semantic else "size",
        )
        scan = await cls.read(browse, query, pages, after)
        report = scan.storage(threshold, limit)
        report["ordering"] = "relevance sample" if semantic else "size descending"
        return report

    @staticmethod
    def period(start: date | None, end: date | None, timezone: str) -> tuple[date, date]:
        try:
            last = end or datetime.now(ZoneInfo(timezone)).date()
            first = start or last - timedelta(days=364)
        except (ValueError, OverflowError, ZoneInfoNotFoundError):
            raise Unavailable from None
        if first > last:
            raise Unavailable
        return first, last

    def activity(self, field: str, timezone: str, start: date, end: date) -> dict[str, object]:
        counts = activity(self.items, field, timezone)
        daily = (end - start).days < 62
        return {
            **self._coverage(),
            **counts,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "interval": "day" if daily else "month",
            "buckets": counts["by_day" if daily else "by_month"],
        }

    def groups(self, group_by: str, search: str, limit: int) -> dict[str, object]:
        """Retain geographic parents to disambiguate cities and states with equal names."""
        if group_by not in {"city", "state", "country", "folder"} or not 1 <= limit <= 100:
            raise Unavailable
        groups: dict[tuple[str, ...], list[Asset]] = defaultdict(list)
        missing = 0
        for a in self.items:
            key = {
                "city": (a.city, a.state, a.country),
                "state": (a.state, a.country),
                "country": (a.country,),
                "folder": (a.folder,),
            }[group_by]
            if not key[0]:
                missing += 1
                continue
            if search.casefold() in key[0].casefold():
                groups[tuple(x or "" for x in key)].append(a)
        rows = []
        for labels, items in sorted(groups.items(), key=lambda pair: (-len(pair[1]), pair[0]))[
            :limit
        ]:
            dates = [a.taken.date() for a in items]
            row: dict[str, object] = {
                "name": labels[0],
                "count": len(items),
                "images": sum(a.kind == "IMAGE" for a in items),
                "videos": sum(a.kind == "VIDEO" for a in items),
                "earliest": min(dates).isoformat(),
                "latest": max(dates).isoformat(),
                "known_bytes": sum(a.size for a in items if a.size is not None and a.size >= 0),
            }
            if group_by in {"city", "state"}:
                row["country"] = labels[-1] or None
            if group_by == "city":
                row["state"] = labels[1] or None
            rows.append(row)
        return {
            **self._coverage(),
            "group_by": group_by,
            "groups": rows,
            "unknown": missing,
            "truncated": len(groups) > limit,
            "full_folders": self.full_folders and group_by == "folder",
        }

    def storage(self, minimum_bytes: int, limit: int) -> dict[str, object]:
        return {
            **self._coverage(),
            "minimum_bytes": minimum_bytes,
            "largest": largest(self.items, minimum_bytes=minimum_bytes, limit=limit),
        }

    def lookup(self, category: str, name: str) -> dict[str, object]:
        matches = catalog(self.items, category, name)
        return {**self._coverage(), "matches": matches[:50], "truncated": len(matches) > 50}
