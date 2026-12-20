from collections import OrderedDict
from dataclasses import dataclass
from secrets import token_urlsafe
from time import monotonic
from uuid import UUID

from sunhive_immich.domain.photos import Query, Scope, Unavailable
from sunhive_immich.ports.library import Library, Renderer


@dataclass(frozen=True)
class Selection:
    ids: tuple[UUID, ...]
    query: Query
    cursor: str | None
    expires: float


class Browse:
    """One instance per stdio session. Never share handles between users."""

    def __init__(self, library: Library, renderer: Renderer, scope: Scope) -> None:
        self.library = library
        self.renderer = renderer
        self.scope = scope
        self.pages: OrderedDict[str, Selection] = OrderedDict()

    def _resolve(self, handle: str) -> Selection:
        page = self.pages.get(handle)
        if page is None or monotonic() >= page.expires:
            self.pages.pop(handle, None)
            raise Unavailable
        return page

    async def search(self, query: Query, after: str | None = None) -> dict[str, object]:
        cursor = None
        if after is not None:
            previous = self._resolve(after)
            if not previous.cursor or previous.query != query:
                raise Unavailable
            cursor = previous.cursor
        result = await self.library.search(query, cursor)
        if cursor and result.cursor == cursor:
            raise Unavailable
        visible = [a for a in result.items if self.scope.allows(a)]
        key = token_urlsafe(18)
        self.pages[key] = Selection(
            tuple(a.id for a in visible), query, result.cursor, monotonic() + 300
        )
        if len(self.pages) > 32:
            self.pages.popitem(last=False)
        return {
            "sheet": key,
            "more": result.cursor is not None,
            "count": len(visible),
            "items": [
                {"number": i, "id": str(a.id), "kind": a.kind, "date": a.taken.date().isoformat()}
                for i, a in enumerate(visible, 1)
            ],
        }

    async def image(self, handle: str, number: int | None = None) -> bytes:
        ids = self._resolve(handle).ids
        if not ids or (number is not None and not 1 <= number <= len(ids)):
            raise Unavailable
        frames: list[bytes] = []
        for asset_id in ids if number is None else (ids[number - 1],):
            current = await self.library.lookup(asset_id)
            if current.id != asset_id or not self.scope.allows(current):
                raise Unavailable
            frames.append(await self.library.rendition(asset_id, preview=number is not None))
        self._resolve(handle)
        return self.renderer.render(frames, sheet=number is None)
