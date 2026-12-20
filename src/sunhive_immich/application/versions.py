"""Ephemeral demo recipes. No file paths, original downloads or image cache."""

import json
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass
from secrets import token_urlsafe

from sunhive_immich.application.browse import Browse
from sunhive_immich.application.processing import Processor
from sunhive_immich.domain.archive import Rendition, digest
from sunhive_immich.domain.limits import MAX_DRAFTS, MAX_STEPS
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.processing import EditRecipe


@dataclass(frozen=True)
class Draft:
    handle: str
    sheet: str
    number: int
    parent: str | None
    steps: tuple[EditRecipe, ...]


class Versions:
    """One history per session. Keep at most 32 drafts and four steps per branch."""

    def __init__(self, processor: Processor):
        self.processor = processor
        self.drafts: dict[str, Draft] = {}

    def _find(self, sheet: str, number: int, handle: str) -> Draft:
        draft = self.drafts.get(handle)
        if draft is None or (sheet, number) != (draft.sheet, draft.number):
            raise Unavailable
        return draft

    async def _replay(
        self, source: bytes, steps: tuple[EditRecipe, ...]
    ) -> AsyncIterator[tuple[EditRecipe, bytes]]:
        """Use the same ordered edits for previews, comparisons and archived ancestors."""
        for recipe in steps:
            source = await self.processor.preview(source, recipe)
            yield recipe, source

    async def _render(self, source: bytes, steps: tuple[EditRecipe, ...]) -> bytes:
        async for _, image in self._replay(source, steps):
            source = image
        return source

    async def preview(
        self, browse: Browse, sheet: str, number: int, recipe: EditRecipe, parent: str | None
    ) -> tuple[str, bytes]:
        steps = () if parent is None else self._find(sheet, number, parent).steps
        if len(steps) >= MAX_STEPS:
            raise Unavailable
        draft = Draft(token_urlsafe(18), sheet, number, parent, (*steps, recipe))
        image = await self._render(await browse.image(sheet, number), draft.steps)
        await browse.selection(sheet)
        if parent is not None:
            self._find(sheet, number, parent)
        if len(self.drafts) >= MAX_DRAFTS:
            # Evict complete families, never leave a dangling parent.
            oldest = next(iter(self.drafts.values()))
            if parent is not None and oldest.sheet == sheet:
                raise Unavailable
            self.drafts = {k: d for k, d in self.drafts.items() if d.sheet != oldest.sheet}
        self.drafts[draft.handle] = draft
        return draft.handle, image

    async def history(self, browse: Browse, sheet: str, number: int) -> dict[str, object]:
        await browse.source_id(sheet, number)
        return {
            "scope": "session",
            "versions": [
                {"version": d.handle, "parent": d.parent, "recipe": asdict(d.steps[-1])}
                for d in self.drafts.values()
                if (d.sheet, d.number) == (sheet, number)
            ],
        }

    async def compare(
        self, browse: Browse, sheet: str, number: int, version: str, baseline: str | None
    ) -> tuple[bytes, bytes]:
        selected = self._find(sheet, number, version)
        previous = self._find(sheet, number, baseline) if baseline is not None else None
        source = await browse.image(sheet, number)
        before = source if previous is None else await self._render(source, previous.steps)
        after = await self._render(source, selected.steps)
        await browse.selection(sheet)
        return before, after

    def require_branch(self, sheet: str, number: int, version: str) -> None:
        """A pending review may outlive draft eviction."""
        self._find(sheet, number, version)

    async def export_branch(
        self, browse: Browse, sheet: str, number: int, version: str
    ) -> tuple[Rendition, ...]:
        branch = self._find(sheet, number, version)
        original = await browse.image(sheet, number)
        root = digest(original)
        source = await browse.source_id(sheet, number)
        records = []
        recipes: list[str] = []
        async for step, image in self._replay(original, branch.steps):
            recipes.append(json.dumps(asdict(step), sort_keys=True, separators=(",", ":")))
            records.append(Rendition(source, root, image, tuple(recipes)))
        await browse.selection(sheet)
        self._find(sheet, number, version)
        return tuple(records)
