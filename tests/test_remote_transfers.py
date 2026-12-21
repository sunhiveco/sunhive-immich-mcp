"""Generated transport fixtures only. No external services or shell tools."""

import asyncio
from base64 import b64encode
from hashlib import sha1
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

import pytest

from sunhive_immich.adapters.export_store import PrivateExports
from sunhive_immich.adapters.v4.transfers import V4Transfers
from sunhive_immich.application.remote_transfers import RemoteTransfers
from sunhive_immich.application.transfers import Transfers
from sunhive_immich.domain.archive import Rendition, digest
from sunhive_immich.domain.operations import Actor
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.transfers import ORIGINAL_BYTES

OWNER, ALBUM, ASSET, SOURCE = (uuid4() for _ in range(4))
JPEG = b"\xff\xd8\xffgenerated preview\xff\xd9"


class Api:
    owner = OWNER
    existing = False
    posts = 0
    adds = 0
    content = JPEG
    name = "preexisting.jpg"

    async def require(self, grants):
        assert "asset.read" in grants

    async def album(self, uid):
        assert uid == ALBUM

    async def asset(self, uid):
        assert uid in (ASSET, SOURCE)
        return {
            "visibility": "timeline",
            "isArchived": False,
            "isTrashed": False,
            "type": "IMAGE",
            "originalFileName": self.name,
            "checksum": b64encode(sha1(JPEG, usedforsecurity=False).digest()).decode(),
        }

    async def request(self, method, path, **kwargs):
        if (method, path) == ("POST", "assets/bulk-upload-check"):
            query = kwargs["body"]["assets"][0]
            assert query["checksum"] == sha1(JPEG, usedforsecurity=False).hexdigest()
            row = {"id": query["id"], "action": "accept"}
            if self.existing:
                row.update(action="reject", reason="duplicate", assetId=str(ASSET))
            return {"results": [row]}
        if (method, path) == ("POST", "assets"):
            self.posts += 1
            self.existing = True
            self.name, data, mime = kwargs["files"]["assetData"]
            assert data == JPEG and mime == "image/jpeg"
            return {"id": str(ASSET), "status": "created"}
        if (method, path) == ("PUT", f"albums/{ALBUM}/assets"):
            self.adds += 1
            return [{"id": str(ASSET), "success": True}]
        if (method, path) == ("GET", "albums"):
            assert kwargs["params"] == {"assetId": str(ASSET)}
            return [{"id": str(ALBUM)}]
        raise AssertionError

    async def download(self, path, *, limit):
        assert limit == ORIGINAL_BYTES
        assert path in (f"assets/{ASSET}/original", f"assets/{SOURCE}/original")
        return self.content


class Session:
    scope = SimpleNamespace(owner=OWNER)
    allow = True

    def __init__(self, directory):
        self.api = Api()
        self.service = RemoteTransfers(
            Actor(OWNER, uuid4()),
            self,
            V4Transfers(self.api),
            PrivateExports(directory),
            lambda: self,
            lambda: self,
            self,
            Transfers(),
            ALBUM,
        )

    async def source_id(self, sheet, number):
        return SOURCE

    async def image(self, sheet, number):
        return JPEG

    async def images(self, sheet, numbers):
        return [JPEG for _ in numbers]

    async def selection(self, sheet):
        return [SimpleNamespace(id=SOURCE), SimpleNamespace(id=ASSET)]

    async def verify_session(self):
        pass

    async def preview(self, data, recipe):
        return JPEG

    async def confirm(self, plan):
        return self.allow

    async def export_branch(self, browse, sheet, number, version):
        return (Rendition(SOURCE, digest(JPEG), JPEG, ("{}",)),)

    def require_branch(self, sheet, number, version):
        pass

    def stage(self, data):
        handle = self.service.staging.begin(len(data), digest(data))
        self.service.staging.append(handle, 0, data)
        return handle


def test_upload_and_duplicate_do_not_reassociate(tmp_path):
    session = Session(tmp_path)
    handles = [session.stage(b"one"), session.stage(b"two")]
    results = asyncio.run(session.service.uploads(handles))
    assert [r.status for r in results] == ["created", "duplicate"]
    assert results[0].copy.album == ALBUM
    assert results[1].copy.album is None
    assert session.api.posts == session.api.adds == 1


def test_uncertain_stops_batch_before_album_or_next_upload(tmp_path):
    session = Session(tmp_path)
    session.api.content = b"unexpected"
    handles = [session.stage(b"first"), session.stage(b"second")]
    results = asyncio.run(session.service.uploads(handles))
    assert [r.status for r in results] == ["uncertain", "skipped"]
    assert session.api.posts == 1 and session.api.adds == 0


def test_derived_copy_has_source_and_denial_causes_no_write(tmp_path):
    session = Session(tmp_path)
    session.allow = False
    result = asyncio.run(session.service.publish("page", 1, "version"))
    assert result.status == "denied" and session.api.posts == 0
    session.allow = True
    result = asyncio.run(session.service.publish("page", 1, "version"))
    assert result.copy.source == SOURCE and result.copy.asset == ASSET
    assert str(SOURCE) in session.api.name


def test_private_exports_and_reviewed_cleanup(tmp_path):
    session = Session(tmp_path)
    service = session.service
    original = asyncio.run(service.original("sheet", 1))
    path = tmp_path / original.file
    assert path.read_bytes() == JPEG and path.stat().st_mode & 0o777 == 0o600
    record = asyncio.run(service.gallery("sheet", [1, 2]))
    with ZipFile(tmp_path / record.file) as archive:
        assert archive.namelist() == ["photo-01.jpg", "manifest.json"]
        assert b"authorized previews" in archive.read("manifest.json")
    assert asyncio.run(service.cleanup(original.file, dry_run=True)) == original
    session.allow = False
    with pytest.raises(Unavailable):
        asyncio.run(service.cleanup(original.file, dry_run=False))
    assert path.is_file()
    session.allow = True
    asyncio.run(service.cleanup(original.file, dry_run=False))
    assert not path.exists() and (tmp_path / record.file).exists()


def test_store_rejects_missing_ownership_changed_content_and_aliases(tmp_path):
    store = PrivateExports(tmp_path)
    record = store.save(JPEG, gallery=False)
    other = PrivateExports(tmp_path)
    for name in (record.file, "../file", "/etc/passwd"):
        with pytest.raises(Unavailable):
            other.inspect(name)
    path = tmp_path / record.file
    alias = tmp_path / "alias"
    alias.hardlink_to(path)
    with pytest.raises(Unavailable):
        store.remove(record)
    alias.unlink()
    path.write_bytes(b"x" * len(JPEG))
    with pytest.raises(Unavailable):
        store.remove(record)
    assert path.exists()
    tmp_path.chmod(0o755)
    with pytest.raises(Unavailable):
        PrivateExports(tmp_path)


def test_inbox_import_rejects_aliases_and_handles_mixed_files(tmp_path):
    session = Session(tmp_path)
    inbox = tmp_path / "inbox"
    inbox.mkdir(mode=0o700)
    file = inbox / "test.jpg"
    file.write_bytes(JPEG)
    file.chmod(0o600)
    (inbox / "link.jpg").symlink_to(file)
    result = asyncio.run(
        session.service.uploads(
            ["link.jpg", "../test.jpg", "https://example.test/x.jpg", "test.jpg"], origin="inbox"
        )
    )
    assert [row.status for row in result] == ["invalid", "invalid", "invalid", "created"]
    assert session.api.posts == 1
    (inbox / "alias.jpg").hardlink_to(file)
    assert asyncio.run(session.service.uploads(["test.jpg"], origin="inbox"))[0].status == "invalid"


def test_inbox_file_replacement_during_approval_fails_closed(tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir(mode=0o700)
    file = inbox / "picture.jpeg"
    file.write_bytes(JPEG)
    file.chmod(0o600)

    class Swap(Session):
        async def confirm(self, plan):
            file.rename(inbox / "previous.jpeg")
            file.write_bytes(JPEG)
            file.chmod(0o600)
            return True

    session = Swap(tmp_path)
    result = asyncio.run(session.service.uploads([file.name], origin="inbox"))
    assert result[0].status == "denied"
    assert session.api.posts == 0


def test_only_own_verified_original_exports_can_be_imported(tmp_path):
    session = Session(tmp_path)
    original = asyncio.run(session.service.original("page", 1))
    bundle = asyncio.run(session.service.gallery("page", [1]))
    result = asyncio.run(session.service.uploads([bundle.file, original.file], origin="export"))
    assert [row.status for row in result] == ["invalid", "created"]
    other = Session(tmp_path)
    assert (
        asyncio.run(other.service.uploads([original.file], origin="export"))[0].status == "invalid"
    )
    (tmp_path / original.file).write_bytes(JPEG + b"changed")
    assert (
        asyncio.run(session.service.uploads([original.file], origin="export"))[0].status
        == "invalid"
    )
    assert session.api.posts == 1


def test_inaccessible_duplicate_is_never_downloaded(tmp_path):
    class Shared(Api):
        existing = True
        downloaded = False

        async def album(self, uid):
            raise Unavailable

        async def download(self, path, *, limit):
            self.downloaded = True
            return JPEG

    api = Shared()
    with pytest.raises(Unavailable):
        asyncio.run(V4Transfers(api).publish(JPEG, None, None))
    assert not api.downloaded and api.posts == api.adds == 0


def test_original_import_requires_explicit_registration(tmp_path):
    from mcp.server.fastmcp import FastMCP

    from sunhive_immich.adapters.transfer_tools import register_transfers

    for uploads, originals in [(True, False), (False, True), (True, True)]:
        app = FastMCP("test")
        register_transfers(
            app,
            Session(tmp_path).service,
            uploads=uploads,
            downloads=False,
            galleries=False,
            originals=originals,
        )
        tools = {tool.name for tool in asyncio.run(app.list_tools())}
        assert ("transfer_import_original" in tools) == (uploads and originals)


def test_original_upload_skips_decoder_and_retains_input_hash(tmp_path):
    class Original(Session):
        async def preview(self, *args):
            raise AssertionError("Original cannot enter decoder")

        async def confirm(self, plan):
            assert b"possible GPS" in plan.steps[0].change.arguments
            assert digest(JPEG).encode() in plan.steps[0].change.arguments
            return True

    session = Original(tmp_path)
    inbox = tmp_path / "inbox"
    inbox.mkdir(mode=0o700)
    source = inbox / "picture.jpeg"
    source.write_bytes(JPEG)
    source.chmod(0o600)
    request = session.service.uploads([source.name], origin="inbox", original=True)
    result = asyncio.run(request)[0]
    assert result.status == "created" and result.copy.sha256 == digest(JPEG)
    record = session.service.exports.save(JPEG, gallery=False)
    request = session.service.uploads([record.file], origin="export", original=True)
    assert asyncio.run(request)[0].status == "duplicate"
    with pytest.raises(Unavailable):
        asyncio.run(session.service.uploads([session.stage(JPEG)], original=True))
    source.rename(inbox / "forged.mp4")
    request = session.service.uploads(["forged.mp4"], origin="inbox", original=True)
    assert asyncio.run(request)[0].status == "invalid"


def test_container_signature_and_truncation():
    from sunhive_immich.domain.transfers import Media, identify_original

    video = b"\x00\x00\x00\x10ftypmp42abcd\x00\x00\x00\x09moovx\x00\x00\x00\x09mdaty"
    assert identify_original(video) == Media.MP4
    assert identify_original(video.replace(b"mp42", b"qt  ")) == Media.MOV
    for invalid in (video[:-1], video.replace(b"mp42", b"heic"), JPEG[:-1]):
        with pytest.raises(Unavailable):
            identify_original(invalid)
