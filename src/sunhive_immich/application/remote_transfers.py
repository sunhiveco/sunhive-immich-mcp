"""Single-session transfer orchestration. Only approved operations can cross boundaries."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from datetime import datetime
from typing import Literal
from uuid import UUID

from sunhive_immich.application.browse import Browse
from sunhive_immich.application.operations import Operations
from sunhive_immich.application.processing import Processor
from sunhive_immich.application.transfers import Transfers, gallery, validate_template
from sunhive_immich.application.versions import Versions
from sunhive_immich.domain.archive import digest
from sunhive_immich.domain.client_edits import ClientEditDraft
from sunhive_immich.domain.operations import Action, Actor, Change, Outcome, Refused, State, Step
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.processing import EditRecipe
from sunhive_immich.domain.transfers import (
    MAX_FOLDER_BYTES,
    MAX_FOLDER_ITEMS,
    ORIGINAL_BYTES,
    Copy,
    Export,
    FolderFile,
    ImportFile,
    Media,
    UploadResult,
    VersionPublication,
    VersionReceipt,
    identify_original,
)
from sunhive_immich.ports.operations import Reviewer
from sunhive_immich.ports.transfers import (
    ExportStore,
    TransferBackend,
    UrlImport,
    VersionLineageStore,
)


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
        *,
        url_import: UrlImport | None = None,
        lineage: VersionLineageStore | None = None,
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
        self.url_import = url_import
        self.lineage = lineage

    async def _session(self, browse: Browse) -> None:
        if self.current() is not browse or browse.scope.owner != self.actor.owner:
            raise Unavailable
        await self.remote.check_read(self.actor.owner)
        await browse.verify_session()

    async def preview_file(self, sheet: str, number: int) -> Export:
        browse = self.current()
        asset = await browse.source_id(sheet, number)
        image = await browse.image(sheet, number)

        async def check() -> str:
            await self._session(browse)
            if await browse.source_id(sheet, number) != asset:
                raise Unavailable
            return digest(image)

        async def save(_: str) -> Export:
            return self.exports.save_preview(image)

        change = _change(
            Action.EXPORT, asset, destination="private workspace", content="single sanitized JPEG"
        )
        return await _Dispatch(self.actor, change, check, save).run(self.reviewer)

    async def folder(
        self, ids: tuple[UUID, ...], *, webp: bool = False, edge: int = 1024, quality: int = 84
    ) -> Export:
        if not 1 <= len(ids) <= MAX_FOLDER_ITEMS or len(set(ids)) != len(ids):
            raise Unavailable
        browse = self.current()
        await self._session(browse)
        files = []
        rows = []
        total = 0
        extension = "webp" if webp else "jpg"
        for index, asset in enumerate(ids, 1):
            await browse.require_asset(asset)
            frame = await browse.library.rendition(asset, preview=True)
            image = await asyncio.to_thread(browse.renderer.render, [frame], sheet=False)
            if webp or edge != 1024 or quality != 84:
                image = await self.processor.export(image, webp=webp, edge=edge, quality=quality)
            total += len(image)
            if total > MAX_FOLDER_BYTES:
                raise Unavailable
            name = f"preview-{index:03}.{extension}"
            files.append(FolderFile(name, image))
            rows.append(
                {"number": index, "file": name, "size": len(image), "sha256": digest(image)}
            )
        manifest = json.dumps({"items": rows}, sort_keys=True).encode()
        if total + len(manifest) > MAX_FOLDER_BYTES:
            raise Unavailable
        files.append(FolderFile("manifest.json", manifest))

        async def check() -> str:
            await self._session(browse)
            for asset in ids:
                await browse.require_asset(asset)
            return digest(manifest)

        async def save(_: str) -> Export:
            return self.exports.save_folder(tuple(files))

        change = _change(
            Action.EXPORT,
            self.actor.owner,
            destination="private folder with manifest",
            content=extension,
            count=len(ids),
            size=total + len(manifest),
            assets=[asset.hex for asset in ids],
        )
        return await _Dispatch(self.actor, change, check, save).run(self.reviewer)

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

    async def gallery(
        self,
        sheet: str,
        numbers: list[int],
        *,
        webp: bool = False,
        edge: int = 1024,
        quality: int = 84,
        template: str = "photo-{number}",
    ) -> Export:
        browse = self.current()
        validate_template(template)
        selected = tuple(numbers)
        frames = await browse.images(sheet, list(selected))
        if webp or edge != 1024 or quality != 84:
            frames = [
                await self.processor.export(frame, webp=webp, edge=edge, quality=quality)
                for frame in frames
            ]
        data = gallery(
            list(zip(selected, frames, strict=True)), generated=False, webp=webp, template=template
        )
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
            content="sanitized WebP previews and ZIP manifest"
            if webp
            else "sanitized JPEG previews and ZIP manifest",
            template=template,
            quality=quality,
            edge=edge,
            assets=[str(assets[i - 1]) for i in selected],
        )
        return await _Dispatch(self.actor, change, check, save).run(self.reviewer)

    async def original_gallery(self, sheet: str, numbers: list[int], template: str) -> Export:
        browse = self.current()
        validate_template(template)
        selected = tuple(numbers)
        if not 1 <= len(selected) <= 4 or len(set(selected)) != len(selected):
            raise Unavailable
        assets = tuple([await browse.source_id(sheet, index) for index in selected])
        versions = tuple(
            [await self.remote.check_download(self.actor.owner, asset) for asset in assets]
        )

        async def check() -> str:
            await self._session(browse)
            for number, asset, version in zip(selected, assets, versions, strict=True):
                if (
                    await browse.source_id(sheet, number) != asset
                    or await self.remote.check_download(self.actor.owner, asset) != version
                ):
                    raise Unavailable
            return digest(json.dumps(versions).encode())

        async def save(_: str) -> Export:
            items = []
            total = 0
            for number, asset, version in zip(selected, assets, versions, strict=True):
                data = await self.remote.download(asset, version)
                total += len(data)
                if total > ORIGINAL_BYTES:
                    raise Unavailable
                items.append((number, data))
            archive = gallery(items, generated=False, originals=True, template=template)
            await check()
            return self.exports.save(archive, gallery=True)

        change = _change(
            Action.EXPORT,
            self.actor.owner,
            destination="private workspace",
            content="original images and video including possible GPS and audio in ZIP",
            assets=[str(asset) for asset in assets],
            template=template,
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
        capture_time: datetime | None = None,
        client_draft: ClientEditDraft | None = None,
    ) -> UploadResult:
        album = self.album
        checksum = digest(data)

        async def check() -> str:
            await self._session(browse)
            await self.remote.check_upload(self.actor.owner, album)
            if validate:
                await validate()
            if (
                source is not None
                and await self.remote.capture_time(self.actor.owner, source) != capture_time
            ):
                raise Unavailable
            return checksum

        async def upload(_: str) -> Copy:
            publication = None
            if client_draft is not None:
                if self.lineage is None:
                    raise Unavailable
                publication = VersionPublication(
                    digest(client_draft.source.asset.bytes + change.arguments),
                    client_draft.source.asset,
                    client_draft.source.captured_at,
                    client_draft.preview_sha256,
                    checksum,
                    album,
                )
                # A reservation survives process loss. If the outcome is unknown,
                # reserve fails instead of silently repeating the remote mutation.
                self.lineage.reserve(publication)
            copy = await self.remote.publish(
                data,
                source,
                album,
                original=original,
                capture_time=capture_time,
                client_edit=client_draft is not None,
                source_revision=client_draft.source.revision if client_draft is not None else None,
            )
            if publication is not None and self.lineage is not None:
                self.lineage.finish(publication, copy)
            return copy

        content = "sanitized JPEG preview"
        if client_draft is not None:
            content = f"native client {client_draft.media.mime} bytes, may include private metadata"
        elif original:
            media = identify_original(data)
            content = f"exact original {media.mime}, including metadata and possible GPS"

        change = _change(
            Action.UPLOAD,
            source or self.actor.owner,
            destination="Immich timeline",
            new_asset_album=str(album) if album else None,
            content=content,
            origin=origin,
            input_sha256=original_checksum,
            capture_time=capture_time.isoformat() if capture_time else None,
            source_revision_sha256=(
                digest(client_draft.source.revision.encode()) if client_draft is not None else None
            ),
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

    async def import_url(self, url: str) -> UploadResult:
        provider = self.url_import
        if provider is None:
            raise Unavailable
        host = provider.host(url)
        fingerprint = digest(url.encode())
        browse = self.current()

        async def check() -> str:
            await self._session(browse)
            await self.remote.check_upload(self.actor.owner, self.album)
            if provider.host(url) != host:
                raise Unavailable
            return fingerprint

        async def fetch(_: str) -> bytes:
            return await provider.fetch(url)

        change = _change(
            Action.EXPORT,
            self.actor.owner,
            operation="Fetch public JPEG into memory",
            host=host,
            url_sha256=fingerprint,
            disclosure="Remote host sees requested path and network address",
        )
        raw = await _Dispatch(self.actor, change, check, fetch).run(self.reviewer)
        await check()
        preview = await self.processor.preview(raw, EditRecipe())
        return await self._publish(
            preview,
            browse,
            origin=f"{host} URL SHA256 {fingerprint}",
            original_checksum=digest(raw),
        )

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
        try:
            if original:
                identify_original(raw)
            data = raw if original else await self.processor.preview(raw, EditRecipe())
        except Unavailable:
            if origin == "staging":
                self.staging.record(key, "invalid")
            raise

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
        keys = (
            tuple(key.removeprefix("sunhive:") for key in handles)
            if origin == "staging"
            else tuple(handles)
        )
        if (
            type(original) is not bool
            or (original and origin == "staging" and not self.staging.originals)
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
            if origin == "staging":
                self.staging.record(key, result.status)
            results.append(result)
            if result.status in ("denied", "uncertain"):
                results.extend(UploadResult("skipped") for _ in keys[len(results) :])
                break
        return results

    async def publish(self, sheet: str, number: int, version: str) -> UploadResult:
        browse, drafts = self.current(), self.drafts()
        image = (await drafts.export_branch(browse, sheet, number, version))[-1]
        try:
            await self._session(browse)
            capture_time = await self.remote.capture_time(self.actor.owner, image.source)
        except Unavailable:
            return UploadResult("denied")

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
            capture_time=capture_time,
        )

    async def publish_client(
        self, sheet: str, number: int, load_draft: Callable[[], Awaitable[ClientEditDraft]]
    ) -> UploadResult:
        """Publish a bounded, validated client result through the same reviewer and adapter."""
        if self.lineage is None:
            raise Unavailable
        browse = self.current()
        await self._session(browse)
        draft = await load_draft()
        source = draft.source
        if (
            draft.actor != self.actor
            or identify_original(draft.content) != draft.media
            or draft.media not in (Media.JPEG, Media.PNG, Media.WEBP)
            or digest(draft.content) != draft.output_sha256
        ):
            raise Unavailable

        async def validate() -> None:
            if await load_draft() != draft or await browse.source_id(sheet, number) != source.asset:
                raise Unavailable
            revision = await self.remote.check_download(self.actor.owner, source.asset)
            if revision != source.revision:
                raise Unavailable

        return await self._publish(
            draft.content,
            browse,
            source.asset,
            validate,
            origin="native client edit",
            original_checksum=draft.preview_sha256,
            capture_time=source.captured_at,
            client_draft=draft,
        )

    async def lookup_client_version(self, derived: UUID) -> VersionReceipt:
        """Release a recorded relationship only while both photos are visible."""
        if self.lineage is None:
            raise Unavailable
        browse = self.current()
        await self._session(browse)
        await browse.require_asset(derived)
        receipt = self.lineage.lookup(derived)
        if receipt is None:
            raise Unavailable
        await browse.require_asset(receipt.publication.source)
        await self._session(browse)
        return receipt
