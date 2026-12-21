"""Single-session transfer orchestration. Only approved operations can cross boundaries."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from typing import Literal
from uuid import UUID

from sunhive_immich.application.browse import Browse
from sunhive_immich.application.operations import Operations
from sunhive_immich.application.processing import Processor
from sunhive_immich.application.transfers import Transfers, gallery
from sunhive_immich.application.versions import Versions
from sunhive_immich.domain.archive import digest
from sunhive_immich.domain.operations import Action, Actor, Change, Outcome, Refused, State, Step
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.processing import EditRecipe
from sunhive_immich.domain.transfers import (
    Copy,
    Export,
    ImportFile,
    UploadResult,
    identify_original,
)
from sunhive_immich.ports.operations import Reviewer
from sunhive_immich.ports.transfers import ExportStore, TransferBackend


class _Dispatch[T]:
    """A single-use effect bound to one immutable plan and a fresh authorization check."""

    def __init__(
        self,
        actor: Actor,
        change: Change,
        check: Callable[[], Awaitable[str]],
        effect: Callable[[str], Awaitable[T]],
    ):
        self.actor = actor
        self.change = change
        self.check = check
        self.effect = effect
        self.output: T | None = None

    async def inspect(self, actor: Actor, change: Change) -> State:
        if actor != self.actor or change != self.change:
            raise Refused
        return State("pending", await self.check())

    async def apply(self, actor: Actor, step: Step) -> State:
        if actor != self.actor or step.change != self.change or self.output is not None:
            raise Refused
        self.output = await self.effect(step.before.content_digest)
        return State("verified", step.before.content_digest)

    async def run(self, reviewer: Reviewer) -> T:
        operations = Operations(self.actor, self, reviewer)
        plan = await operations.preview((self.change,))
        result = await operations.execute(plan.id)
        if result.outcome == Outcome.UNCERTAIN:
            raise _Uncertain
        if result.outcome != Outcome.COMPLETE or self.output is None:
            raise Unavailable
        return self.output


class _Uncertain(Unavailable):
    """Reconcile the destination before submitting any new operation."""


def _change(action: Action, target: UUID, **details: object) -> Change:
    return Change(action, target, json.dumps(details, sort_keys=True).encode())


class RemoteTransfers:
    def __init__(
        self,
        actor: Actor,
        reviewer: Reviewer,
        remote: TransferBackend,
        exports: ExportStore,
        current: Callable[[], Browse],
        drafts: Callable[[], Versions],
        processor: Processor,
        staging: Transfers,
        album: UUID | None = None,
    ):
        self.actor = actor
        self.reviewer = reviewer
        self.remote = remote
        self.exports = exports
        self.current = current
        self.drafts = drafts
        self.processor = processor
        self.staging = staging
        self.album = album

    async def _session(self, browse: Browse) -> None:
        if self.current() is not browse or browse.scope.owner != self.actor.owner:
            raise Unavailable
        await self.remote.check_read(self.actor.owner)
        await browse.verify_session()

    async def original(self, sheet: str, number: int) -> Export:
        browse = self.current()
        asset = await browse.source_id(sheet, number)

        async def check() -> str:
            await self._session(browse)
            if await browse.source_id(sheet, number) != asset:
                raise Unavailable
            return await self.remote.check_download(self.actor.owner, asset)

        async def save(revision: str) -> Export:
            data = await self.remote.download(asset, revision)
            if await check() != revision:
                raise Unavailable
            return self.exports.save(data, gallery=False)

        change = _change(
            Action.EXPORT,
            asset,
            destination="private workspace",
            content="original including metadata and possible GPS",
        )
        return await _Dispatch(self.actor, change, check, save).run(self.reviewer)

    async def gallery(self, sheet: str, numbers: list[int]) -> Export:
        browse = self.current()
        selected = tuple(numbers)
        frames = await browse.images(sheet, list(selected))
        data = gallery(list(zip(selected, frames, strict=True)), generated=False)
        assets = tuple(item.id for item in await browse.selection(sheet))

        async def check() -> str:
            await self._session(browse)
            if tuple(item.id for item in await browse.selection(sheet)) != assets:
                raise Unavailable
            return digest(data)

        async def save(_: str) -> Export:
            return self.exports.save(data, gallery=True)

        change = _change(
            Action.EXPORT,
            self.actor.owner,
            destination="private workspace",
            content="sanitized JPEG previews and ZIP manifest",
            assets=[str(assets[i - 1]) for i in selected],
        )
        return await _Dispatch(self.actor, change, check, save).run(self.reviewer)

    async def cleanup(self, name: str, *, dry_run: bool) -> Export:
        record = self.exports.inspect(name)
        if dry_run:
            return record

        async def check() -> str:
            await self.remote.check_read(self.actor.owner)
            if self.exports.inspect(name) != record:
                raise Unavailable
            return record.sha256

        async def remove(_: str) -> Export:
            self.exports.remove(record)
            return record

        change = _change(
            Action.EXPORT, self.actor.owner, permanently_delete_local_export=asdict(record)
        )
        return await _Dispatch(self.actor, change, check, remove).run(self.reviewer)

    async def _publish(
        self,
        data: bytes,
        browse: Browse,
        source: UUID | None = None,
        validate: Callable[[], Awaitable[None]] | None = None,
        recipes: tuple[str, ...] = (),
        origin: str = "draft",
        original_checksum: str | None = None,
        original: bool = False,
    ) -> UploadResult:
        album = self.album
        checksum = digest(data)

        async def check() -> str:
            await self._session(browse)
            await self.remote.check_upload(self.actor.owner, album)
            if validate:
                await validate()
            return checksum

        async def upload(_: str) -> Copy:
            return await self.remote.publish(data, source, album, original=original)

        change = _change(
            Action.UPLOAD,
            source or self.actor.owner,
            destination="Immich timeline",
            new_asset_album=str(album) if album else None,
            content=(
                f"exact original {identify_original(data).mime}, including metadata and possible GPS"
                if original
                else "sanitized JPEG preview"
            ),
            origin=origin,
            input_sha256=original_checksum,
            size=len(data),
            sha256=checksum,
            recipes=recipes,
            verification="duplicate check and original download for byte comparison",
        )
        try:
            result = await _Dispatch(self.actor, change, check, upload).run(self.reviewer)
        except _Uncertain:
            return UploadResult("uncertain")
        except (Refused, Unavailable):
            return UploadResult("denied")
        return UploadResult("duplicate" if result.duplicate else "created", result)

    async def _submit(
        self,
        browse: Browse,
        key: str,
        origin: Literal["staging", "inbox", "export"],
        original: bool,
    ) -> UploadResult:
        item: ImportFile | None = None
        if origin == "staging":
            raw = self.staging.finish(key)
        else:
            item = self.exports.load(key, exported=origin == "export", original=original)
            raw = item.data
        data = raw if original else await self.processor.preview(raw, EditRecipe())

        async def validate() -> None:
            if (
                item is not None
                and self.exports.load(key, exported=origin == "export", original=original) != item
            ):
                raise Unavailable

        return await self._publish(
            data,
            browse,
            validate=validate,
            origin=origin if item is None else f"{origin}/{key}",
            original_checksum=digest(raw),
            original=original,
        )

    async def uploads(
        self,
        handles: list[str],
        *,
        origin: Literal["staging", "inbox", "export"] = "staging",
        original: bool = False,
    ) -> list[UploadResult]:
        keys = tuple(handles)
        if (
            type(original) is not bool
            or (original and origin == "staging")
            or origin not in ("staging", "inbox", "export")
            or not 1 <= len(keys) <= 4
            or len(set(keys)) != len(keys)
        ):
            raise Unavailable
        browse = self.current()
        results = []
        for key in keys:
            try:
                result = await self._submit(browse, key, origin, original)
            except Unavailable:
                results.append(UploadResult("invalid"))
                continue
            results.append(result)
            if result.status in ("denied", "uncertain"):
                results.extend(UploadResult("skipped") for _ in keys[len(results) :])
                break
        return results

    async def publish(self, sheet: str, number: int, version: str) -> UploadResult:
        browse, drafts = self.current(), self.drafts()
        image = (await drafts.export_branch(browse, sheet, number, version))[-1]

        async def validate() -> None:
            if (
                await browse.source_id(sheet, number) != image.source
                or digest(await browse.image(sheet, number)) != image.original
                or self.drafts() is not drafts
            ):
                raise Unavailable
            drafts.require_branch(sheet, number, version)

        return await self._publish(
            image.content,
            browse,
            image.source,
            validate,
            image.recipes,
            original_checksum=image.original,
        )
