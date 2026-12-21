"""Owner-scoped reports. Every projection works only on the same authorized scan."""

from dataclasses import dataclass
from datetime import date

from sunhive_immich.application.browse import Browse
from sunhive_immich.application.discovery import catalog, largest, summarize
from sunhive_immich.domain.photos import Asset, Query


@dataclass(slots=True)
class Insights:
    items: list[Asset]
    complete: bool

    @classmethod
    async def read(cls, browse: Browse, query: Query, pages: int) -> "Insights":
        items, complete = await browse.scan(query, pages)
        return cls(items, complete)

    def _coverage(self) -> dict[str, object]:
        report: dict[str, object] = {
            "scope": "authorized matches",
            "scanned": len(self.items),
            "complete": self.complete,
        }
        if not self.complete:
            report["reason"] = (
                "More pages remain. Counts and rankings cover only the scanned sample. Narrow the search."
            )
        return report

    def overview(self, on_day: date | None = None) -> dict[str, object]:
        report = summarize(self.items, on_day)
        return {**self._coverage(), **report, "on_day": on_day.isoformat() if on_day else None}

    def storage(self, minimum_bytes: int, limit: int) -> dict[str, object]:
        return {
            **self._coverage(),
            "minimum_bytes": minimum_bytes,
            "largest": largest(self.items, minimum_bytes=minimum_bytes, limit=limit),
        }

    def lookup(self, category: str, name: str) -> dict[str, object]:
        matches = catalog(self.items, category, name)
        return {**self._coverage(), "matches": matches[:50], "truncated": len(matches) > 50}
