import asyncio
from collections import OrderedDict
from dataclasses import dataclass, replace
from secrets import token_urlsafe
from time import monotonic
from uuid import UUID

from sunhive_immich.domain.photos import Asset, Query, Scope, Unavailable
from sunhive_immich.domain.processing import Grid
from sunhive_immich.ports.library import Library, Renderer


@dataclass(frozen=True)
class Selection:
    ids: tuple[UUID, ...]
    query: Query
    cursor: str | None
    expires: float


class Browse:
    """One instance per MCP session. Store identifiers only, never image bytes."""

    def __init__(self, library: Library, renderer: Renderer, scope: Scope) -> None:
        self.library = library
        self.renderer = renderer
        self.scope = scope
        self.scans: OrderedDict[str, Selection] = OrderedDict()
        self.pages: OrderedDict[str, Selection] = OrderedDict()

    @classmethod
    async def pilot(
        cls,
        library: Library,
        renderer: Renderer,
        expected_owner: UUID,
        album: UUID,
        *,
        approved: frozenset[UUID],
        excluded: frozenset[UUID] = frozenset(),
    ) -> "Browse":
        """Scope a separately supplied client to exactly one designated test album."""
        scope = cls.restricted_scope(expected_owner, album, approved=approved, excluded=excluded)
        if await library.principal() != expected_owner:
            raise Unavailable
        return cls(library, renderer, scope)

    @staticmethod
    def restricted_scope(
        expected_owner: UUID,
        album: UUID,
        *,
        approved: frozenset[UUID],
        excluded: frozenset[UUID] = frozenset(),
    ) -> Scope:
        if (
            not isinstance(album, UUID)
            or album.int == 0
            or album in excluded
            or not isinstance(approved, frozenset)
            or not approved
            or any(not isinstance(value, UUID) or not value.int for value in approved)
        ):
            raise Unavailable
        return Scope(
            expected_owner,
            allowed_albums=frozenset({album}),
            excluded_albums=excluded,
            approved_assets=approved,
        )

    async def verify_session(self) -> None:
        if (
            self.scope.approved_assets is not None
            and await self.library.principal() != self.scope.owner
        ):
            raise Unavailable

    def dimensions(self, data: bytes) -> tuple[int, int]:
        return self.renderer.dimensions(data)

    async def features(self) -> frozenset[str]:
        return await self.library.features()

    def _resolve(self, handle: str) -> Selection:
        page = self.pages.get(handle)
        if page is None or monotonic() >= page.expires:
            self.pages.pop(handle, None)
            raise Unavailable
        return page

    async def _authorized(self, asset_id: UUID) -> Asset | None:
        if not self.scope.accepts_id(asset_id):
            return None
        asset = await self.library.lookup(asset_id)
        if asset.id != asset_id or not self.scope.candidate(asset):
            return None
        memberships = await self.library.albums(asset_id)
        if memberships is None:
            return None
        asset = replace(asset, albums=memberships)
        if not self.scope.allows(asset):
            return None
        if self.scope.allowed_albums:
            asset = replace(
                asset, albums=tuple(a for a in asset.albums if a.id in self.scope.allowed_albums)
            )
        if self.scope.full_folders:
            asset = replace(asset, folder=asset.directory)
        return replace(asset, directory=None)

    async def require_asset(self, asset_id: UUID) -> Asset:
        result = await self._authorized(asset_id)
        if result is None:
            raise Unavailable
        return result

    async def _page(self, query: Query, cursor: str | None) -> tuple[list[Asset], str | None]:
        required = (
            {"timeline", "archive", "hidden"} if query.visibility == "all" else {query.visibility}
        )
        if (
            not required <= self.scope.visibility
            or query.limit > 25
            and (self.scope.approved_assets is not None or self.scope.prefixes)
        ):
            raise Unavailable
        if self.scope.allowed_albums:
            if len(self.scope.allowed_albums) != 1:
                raise Unavailable
            if query.unfiled or set(query.albums) - self.scope.allowed_albums:
                return [], None
            query = replace(query, albums=tuple(self.scope.allowed_albums))
        if query.text or query.reference or query.ocr or query.people:
            features = await self.library.features()
            if (
                (query.text or query.reference)
                and "smartSearch" not in features
                or query.ocr
                and "ocr" not in features
                or query.people
                and "facialRecognition" not in features
            ):
                raise Unavailable
        if query.reference:
            await self.require_asset(query.reference)
        result = await self.library.search(query, cursor)
        if cursor and result.cursor == cursor:
            raise Unavailable
        visible = []
        for candidate in result.items:
            if not self.scope.candidate(candidate) or candidate.visibility not in required:
                continue
            item = await self._authorized(candidate.id)
            if item is None or item.visibility not in required:
                continue
            if (
                (query.folder is not None and item.folder != query.folder)
                or set(query.people) - {p.id for p in item.people}
                or set(query.tags) - {t.id for t in item.tags}
                or set(query.albums) - {a.id for a in item.albums}
                or query.unfiled
                and item.albums
            ):
                continue
            visible.append(item)
        return visible, result.cursor

    async def search(self, query: Query, after: str | None = None) -> dict[str, object]:
        cursor = None
        if after is not None:
            previous = self._resolve(after)
            if not previous.cursor or previous.query != query:
                raise Unavailable
            cursor = previous.cursor
        visible, token = await self._page(query, cursor)
        return self._remember(visible, query, token)

    async def lookup(self, ids: tuple[UUID, ...]) -> dict[str, object]:
        """Create an ordered, non-pageable sheet only after verifying every requested ID."""
        if not 1 <= len(ids) <= 50 or len(set(ids)) != len(ids) or any(not i.int for i in ids):
            raise Unavailable
        visible = [await self.require_asset(uid) for uid in ids]
        return self._remember(visible, Query(limit=len(ids)), None)

    def _remember(self, visible: list[Asset], query: Query, token: str | None) -> dict[str, object]:
        key = token_urlsafe(18)
        self.pages[key] = Selection(tuple(a.id for a in visible), query, token, monotonic() + 300)
        if len(self.pages) > 32:
            self.pages.popitem(last=False)
        return {
            "sheet": key,
            "more": token is not None,
            "count": len(visible),
            "items": [
                {"number": i, "id": str(a.id), "kind": a.kind, "date": a.taken.date().isoformat()}
                for i, a in enumerate(visible, 1)
            ],
        }

    async def scan(self, query: Query, pages: int = 4) -> tuple[list[Asset], bool]:
        """Share bounded traversal between counts and reports without evicting search sheets."""
        items, next_handle = await self.scan_window(query, pages, retain=False)
        return items, next_handle is None

    async def scan_window(
        self, query: Query, pages: int, after: str | None = None, *, retain: bool = True
    ) -> tuple[list[Asset], str | None]:
        """Bind continuation to the identical predicates. Never retain results or image bytes."""
        if query.random or type(pages) is not int or not 1 <= pages <= 4:
            raise Unavailable
        query = replace(query, limit=25)
        seen: dict[UUID, Asset] = {}
        cursors: set[str] = set()
        cursor = None
        if after is not None:
            previous = self.scans.get(after)
            if (
                previous is None
                or previous.query != query
                or previous.expires <= monotonic()
                or not previous.cursor
            ):
                raise Unavailable
            cursor = previous.cursor
            cursors.add(cursor)
        for _ in range(pages):
            items, cursor = await self._page(query, cursor)
            if len(items) > query.limit:
                raise Unavailable
            seen.update((item.id, item) for item in items)
            if not cursor:
                return list(seen.values()), None
            if cursor in cursors:
                raise Unavailable
            cursors.add(cursor)
        handle = token_urlsafe(18)
        if retain:
            self.scans[handle] = Selection((), query, cursor, monotonic() + 300)
            if len(self.scans) > 32:
                self.scans.popitem(last=False)
        return list(seen.values()), handle

    async def count(self, query: Query) -> dict[str, object]:
        """Only report exact counts when all result pages were visited."""
        seen, complete = await self.scan(query)
        if complete:
            return {"count": len(seen), "complete": True}
        return {
            "count": len(seen),
            "complete": False,
            "reason": "Narrow the query to count all matches.",
        }

    async def selection(self, handle: str) -> list[Asset]:
        items = [await self.require_asset(asset_id) for asset_id in self._resolve(handle).ids]
        self._resolve(handle)
        return items

    async def source_id(self, sheet: str, number: int) -> UUID:
        items = await self.selection(sheet)
        if not 1 <= number <= len(items):
            raise Unavailable
        return items[number - 1].id

    async def images(
        self, sheet: str, numbers: list[int], *, thumbnail: bool = False, extended: bool = False
    ) -> list[bytes]:
        """Resolve a distinct batch and reauthorize the sheet before releasing it."""
        indices = tuple(numbers)
        if not 1 <= len(indices) <= (20 if thumbnail and extended else 6 if extended else 4) or len(
            set(indices)
        ) != len(indices):
            raise Unavailable
        frames = [await self.image(sheet, n, thumbnail=thumbnail) for n in indices]
        await self.selection(sheet)
        return frames

    async def image(
        self,
        handle: str,
        number: int | None = None,
        *,
        thumbnail: bool = False,
        grid: Grid | None = None,
    ) -> bytes:
        ids = self._resolve(handle).ids
        if not ids or (number is not None and not 1 <= number <= len(ids)):
            raise Unavailable
        frames: list[bytes] = []
        selected = ids if number is None else (ids[number - 1],)
        for asset_id in selected:
            await self.require_asset(asset_id)
            frames.append(
                await self.library.rendition(asset_id, preview=number is not None and not thumbnail)
            )
        if grid:
            result = await asyncio.to_thread(self.renderer.render, frames, sheet=True, grid=grid)
        else:
            result = await asyncio.to_thread(
                self.renderer.render, frames, sheet=number is None, thumbnail=thumbnail
            )
        for asset_id in selected:
            await self.require_asset(asset_id)
        self._resolve(handle)
        return result
