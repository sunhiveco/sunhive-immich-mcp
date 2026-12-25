"""Generated transport fixtures only. No external services or shell tools."""

import asyncio
import json
from base64 import b64encode
from datetime import datetime
from hashlib import sha1
from shutil import copytree
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

import pytest

from sunhive_immich.adapters.database.sqlite.version_lineage import VersionLineage
from sunhive_immich.adapters.export_store import PrivateExports
from sunhive_immich.adapters.v4.transfers import V4Transfers
from sunhive_immich.application.remote_transfers import RemoteTransfers
from sunhive_immich.application.transfers import Transfers
from sunhive_immich.domain.archive import Rendition, digest
from sunhive_immich.domain.client_edits import ClientEditDraft, ClientEditSource
from sunhive_immich.domain.operations import Actor
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.transfers import ORIGINAL_BYTES, Media

OWNER, ALBUM, ASSET, SOURCE = (uuid4() for _ in range(4))
JPEG = b"\xff\xd8\xffgenerated preview\xff\xd9"
SOURCE_CAPTURE = "2020-01-02T03:04:05.678-05:00"


class Api:
    owner = OWNER
    existing = False
    posts = 0
    adds = 0
    content = JPEG
    name = "preexisting.jpg"
    source_capture = SOURCE_CAPTURE
    uploaded_capture = SOURCE_CAPTURE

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
            "fileCreatedAt": self.source_capture if uid == SOURCE else self.uploaded_capture,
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
            self.uploaded_capture = kwargs["data"]["fileCreatedAt"]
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
    invisible = None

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

    async def require_asset(self, asset):
        if asset not in (SOURCE, ASSET) or asset == self.invisible:
            raise Unavailable
        return SimpleNamespace(id=asset)

    async def verify_session(self):
        pass

    async def preview(self, data, recipe):
        return JPEG

    async def confirm(self, plan):
        self.reviewed = json.loads(plan.steps[0].change.arguments)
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
    captured = datetime.fromisoformat(SOURCE_CAPTURE)
    assert datetime.fromisoformat(session.reviewed["capture_time"]) == captured
    assert datetime.fromisoformat(session.api.uploaded_capture) == captured


def test_capture_time_changes_during_review(tmp_path):
    class Shifted(Session):
        async def confirm(self, plan):
            self.api.source_capture = "2021-01-02T03:04:05.678-05:00"
            return True

    session = Shifted(tmp_path)
    result = asyncio.run(session.service.publish("page", 1, "version"))
    assert result.status == "denied" and session.api.posts == 0


def test_capture_time_mismatch_after_upload_is_uncertain(tmp_path):
    session = Session(tmp_path)

    class Changed(Api):
        async def request(self, method, path, **kwargs):
            result = await super().request(method, path, **kwargs)
            if (method, path) == ("POST", "assets"):
                self.uploaded_capture = "2021-01-02T03:04:05.678-05:00"
            return result

    api = Changed()
    session.service.remote = V4Transfers(api)
    result = asyncio.run(session.service.publish("page", 1, "version"))
    assert result.status == "uncertain" and api.posts == 1 and api.adds == 0


def _client_draft(session):
    return ClientEditDraft(
        session.service.actor,
        ClientEditSource(
            SOURCE,
            b64encode(sha1(JPEG, usedforsecurity=False).digest()).decode(),
            datetime.fromisoformat(SOURCE_CAPTURE),
        ),
        digest(b"source preview"),
        digest(JPEG),
        Media.JPEG,
        JPEG,
    )


def test_client_publication_preserves_capture_and_records_scoped_lineage(tmp_path):
    session = Session(tmp_path)
    session.service.lineage = VersionLineage(tmp_path, OWNER, "fixture.example")

    async def load_draft():
        return _client_draft(session)

    session.allow = False
    assert asyncio.run(session.service.publish_client("page", 1, load_draft)).status == "denied"
    assert session.api.posts == 0
    session.allow = True
    result = asyncio.run(session.service.publish_client("page", 1, load_draft))
    assert result.status == "created" and result.copy.source == SOURCE
    assert session.reviewed["origin"] == "native client edit"
    assert "may include private metadata" in session.reviewed["content"]
    reopened = VersionLineage(tmp_path, OWNER, "fixture.example")
    receipt = reopened.lookup(ASSET)
    assert receipt.derived == ASSET
    assert receipt.publication.source == SOURCE
    assert receipt.publication.captured_at == datetime.fromisoformat(SOURCE_CAPTURE)
    assert receipt.publication.output_sha256 == digest(JPEG)
    assert VersionLineage(tmp_path, uuid4(), "fixture.example").lookup(ASSET) is None
    assert VersionLineage(tmp_path, OWNER, "other.example").lookup(ASSET) is None
    session.service.lineage = reopened
    assert asyncio.run(session.service.lookup_client_version(ASSET)) == receipt
    for hidden in (SOURCE, ASSET):
        session.invisible = hidden
        with pytest.raises(Unavailable):
            asyncio.run(session.service.lookup_client_version(ASSET))


def test_unverified_client_save_reservation_blocks_repeat(tmp_path):
    session = Session(tmp_path)
    client = session.service
    client.lineage = VersionLineage(tmp_path, OWNER, "fixture.example")
    session.api.content = b"unverified response"

    async def load_draft():
        return _client_draft(session)

    assert asyncio.run(client.publish_client("page", 1, load_draft)).status == "uncertain"
    assert session.api.posts == 1 and client.lineage.lookup(ASSET) is None
    client.lineage = VersionLineage(tmp_path, OWNER, "fixture.example")
    assert asyncio.run(client.publish_client("page", 1, load_draft)).status == "uncertain"
    assert session.api.posts == 1 and session.api.adds == 0


@pytest.mark.parametrize("interrupt", [False, True], ids=["verified", "interrupted"])
def test_client_publication_recovers_receipts_and_reservations_from_backup(tmp_path, interrupt):
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    session = Session(private)

    class ExitBeforeReceipt(VersionLineage):
        def finish(self, publication, copy):
            # The adapter has verified the committed upload before reaching this boundary.
            assert copy.asset == ASSET and copy.source == SOURCE and not copy.duplicate
            assert copy.sha256 == publication.output_sha256 == digest(JPEG)
            raise asyncio.CancelledError

    session.service.lineage = (ExitBeforeReceipt if interrupt else VersionLineage)(
        private, OWNER, "fixture.example"
    )

    async def original_draft():
        return _client_draft(session)

    if interrupt:
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(session.service.publish_client("page", 1, original_draft))
    else:
        assert asyncio.run(session.service.publish_client("page", 1, original_draft)).status == (
            "created"
        )

    # Keep the disposable provider state and rebuild SunHive from a stopped store copy.
    restored = tmp_path / "restored"
    copytree(private, restored)
    restarted = Session(restored)
    restarted.service.remote = V4Transfers(session.api)
    restarted.service.lineage = VersionLineage(restored, OWNER, "fixture.example")

    async def restored_draft():
        return _client_draft(restarted)

    if interrupt:
        with pytest.raises(Unavailable):
            asyncio.run(restarted.service.lookup_client_version(ASSET))
    else:
        receipt = asyncio.run(restarted.service.lookup_client_version(ASSET))
        assert receipt.derived == ASSET
        assert receipt.publication.source == SOURCE
        assert receipt.publication.captured_at == datetime.fromisoformat(SOURCE_CAPTURE)
        assert receipt.publication.output_sha256 == digest(JPEG)

    repeated = asyncio.run(restarted.service.publish_client("page", 1, restored_draft))
    assert repeated.status == "uncertain" and repeated.copy is None
    assert session.api.posts == session.api.adds == 1


@pytest.mark.parametrize("change", ["source", "authorization"])
def test_client_save_rechecks_after_duplicate_lookup(tmp_path, change):
    class SourceChanged(Api):
        changed = False

        async def request(self, method, path, **kwargs):
            result = await super().request(method, path, **kwargs)
            if (method, path) == ("POST", "assets/bulk-upload-check"):
                self.changed = True
            return result

        async def asset(self, uid):
            row = await super().asset(uid)
            if change == "source" and self.changed and uid == SOURCE:
                row["checksum"] = b64encode(bytes(20)).decode()
            return row

    session = Session(tmp_path)
    api = SourceChanged()

    async def authorize():
        if change == "authorization" and api.changed:
            raise Unavailable

    session.service.remote = V4Transfers(api, authorize_mutation=authorize)
    session.service.lineage = VersionLineage(tmp_path, OWNER, "fixture.example")

    async def load_draft():
        return _client_draft(session)

    result = asyncio.run(session.service.publish_client("page", 1, load_draft))
    assert result.status == "uncertain" and api.posts == 0
    api.changed = False
    session.service.remote = V4Transfers(api)
    assert asyncio.run(session.service.publish_client("page", 1, load_draft)).status == "uncertain"
    assert api.posts == api.adds == 0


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


def test_resumable_staging_recovery_and_receipts(tmp_path):
    from sunhive_immich.adapters.database.sqlite.staging import UploadJournal

    now = 5

    def session(owner=OWNER):
        return Transfers(lambda: now, journal=UploadJournal(tmp_path, owner), originals=True)

    first = session()
    handle = first.begin(len(JPEG), digest(JPEG))
    first.append(handle, 0, JPEG[:4])
    with pytest.raises(Unavailable):
        session(uuid4()).status(handle)
    resumed = session()
    assert resumed.begin(len(JPEG), digest(JPEG)) == handle
    assert resumed.status(handle).received == 4
    assert resumed.append(handle, 0, JPEG[:4]).received == 4
    with pytest.raises(Unavailable):
        resumed.append(handle, 0, b"bad!")
    resumed.append(handle, 4, JPEG[4:])
    assert session().finish(handle) == JPEG
    assert session().status(handle).state == "uncertain"
    with pytest.raises(Unavailable):
        resumed.finish(handle)
    resumed.record(handle, "created")
    assert session().status(handle).state == "created"
    now += 86401
    with pytest.raises(Unavailable):
        session().status(handle)


def test_staged_original_and_cancellation(tmp_path):
    from sunhive_immich.adapters.database.sqlite.staging import UploadJournal

    journal = UploadJournal(tmp_path, OWNER)
    client = Session(tmp_path)
    client.service.staging = Transfers(journal=journal, originals=True)
    key = client.stage(JPEG)
    assert asyncio.run(client.service.uploads([key], original=True))[0].status == "created"
    assert Transfers(journal=journal).status(key).state == "created"
    pending = client.stage(b"unused")
    assert client.service.staging.cancel(pending) == 6
    assert Transfers(journal=journal).status(pending).state == "cancelled"
    with pytest.raises(Unavailable):
        client.service.staging.begin(ORIGINAL_BYTES + 1, digest(b"unused"))


def test_private_journal_rejects_alias(tmp_path):
    from sunhive_immich.adapters.database.sqlite.staging import UploadJournal

    (tmp_path / f"sunhive-uploads-{OWNER.hex}.sqlite3").symlink_to(tmp_path / "another")
    with pytest.raises(Unavailable):
        UploadJournal(tmp_path, OWNER)
    assert not (tmp_path / "another").exists()


def test_gallery_options_and_age_scan(tmp_path):
    class Converted(Session):
        async def export(self, frame, *, webp, edge, quality):
            assert webp and edge == 96 and quality == 60
            return b"fixture"

    service = Converted(tmp_path).service
    record = asyncio.run(
        service.gallery("sheet", [1, 2], webp=True, edge=96, quality=60, template="scene-{number}")
    )
    with ZipFile(tmp_path / record.file) as bundle:
        assert bundle.namelist() == ["scene-01.webp", "manifest.json"]
        assert bundle.read("scene-01.webp") == b"fixture"
    original = asyncio.run(service.original_gallery("sheet", [1], "source-{number}"))
    with ZipFile(tmp_path / original.file) as bundle:
        assert bundle.read("source-01.jpg") == JPEG
    assert service.exports.aged(24) == []
    assert service.exports.aged(0) == [record, original]
    for template in ("../{number}", "{number.__class__}", "a/b{number}", "flat"):
        with pytest.raises(Unavailable):
            asyncio.run(service.gallery("sheet", [1], template=template))


def test_staged_client_reference(tmp_path):
    client = Session(tmp_path)
    handle = client.stage(JPEG)
    reference = f"sunhive:{handle}"
    with pytest.raises(Unavailable):
        asyncio.run(client.service.uploads([handle, reference]))
    assert asyncio.run(client.service.uploads([reference]))[0].status == "created"


@pytest.mark.parametrize(
    "url",
    [
        "http://approved.example/a.jpg",
        "https://approved.example.evil/a.jpg",
        "https://approved.example@other.example/a.jpg",
        "https://approved.example:8080/a.jpg",
        "https://approved.example/a.jpg?secret",
        "https://approved.example/%2e%2e/secret",
        "https://approved.example/a/../x.jpg",
        "https://127.0.0.1/a.jpg",
    ],
)
def test_allowlist_is_literal_and_path_restricted(url):
    from sunhive_immich.adapters.url_import import HttpsImport

    with pytest.raises(Unavailable):
        HttpsImport(frozenset({"approved.example"})).host(url)


def test_credential_free_download_pins_public_ip_and_rejects_redirects(monkeypatch):
    import httpx

    from sunhive_immich.adapters.url_import import HttpsImport

    async def flow():
        answers = ["8.8.8.8", "127.0.0.1"]
        calls = []
        status = 302

        async def resolve(host, port, **kwargs):
            assert host == "approved.example." and port == 443
            return [(None, None, None, None, (address, 443)) for address in answers]

        async def handle(transport, request):
            calls.append(1)
            assert request.url.host == "8.8.8.8"
            assert (
                request.headers["Host"] == request.extensions["sni_hostname"] == "approved.example"
            )
            assert not {"authorization", "x-api-key", "cookie"} & set(request.headers)
            return httpx.Response(
                status,
                headers={"content-type": "image/jpeg", "location": "https://other.example/"},
                stream=httpx.ByteStream(JPEG),
            )

        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
        monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
        source = HttpsImport(frozenset({"approved.example"}))
        url = "https://approved.example/a.jpg"
        with pytest.raises(Unavailable):
            await source.fetch(url)
        assert not calls
        answers.pop()
        with pytest.raises(Unavailable):
            await source.fetch(url)
        assert len(calls) == 1
        status = 200
        assert await source.fetch(url) == JPEG

    asyncio.run(flow())


@pytest.mark.parametrize(
    "decisions,fetches,posts", [([False], 0, 0), ([True, False], 1, 0), ([True, True], 1, 1)]
)
def test_url_requires_two_independent_decisions(tmp_path, decisions, fetches, posts):
    class Reviewed(Session):
        calls = 0

        def host(self, url):
            return "approved.example"

        async def fetch(self, url):
            self.calls += 1
            return JPEG

        async def confirm(self, plan):
            assert b"not-displayed" not in plan.steps[0].change.arguments
            return decisions.pop(0)

    client = Reviewed(tmp_path)
    client.service.url_import = client
    request = client.service.import_url("https://approved.example/not-displayed.jpg")
    if fetches:
        asyncio.run(request)
    else:
        with pytest.raises(Unavailable):
            asyncio.run(request)
    assert client.calls == fetches and client.api.posts == posts and not decisions


class FolderSession(Session):
    def __init__(self, directory):
        super().__init__(directory)
        self.library = self
        self.renderer = self

    async def require_asset(self, asset):
        return SimpleNamespace(id=asset)

    async def rendition(self, asset, *, preview):
        assert preview
        return JPEG

    def render(self, frames, *, sheet):
        assert not sheet
        return frames[0]


def test_browser_folder_and_verified_removal(tmp_path):
    service = FolderSession(tmp_path).service
    ids = tuple(uuid4() for _ in range(200))
    receipt = asyncio.run(service.folder(ids))
    folder = tmp_path / receipt.file
    assert folder.stat().st_mode & 0o777 == 0o700
    manifest = (folder / "manifest.json").read_bytes()
    assert digest(manifest) == receipt.sha256
    assert len(json.loads(manifest)["items"]) == 200
    assert (folder / "preview-200.jpg").read_bytes() == JPEG
    assert receipt in service.exports.aged(0)
    unexpected = folder / "unrelated"
    unexpected.write_bytes(b"preserve")
    with pytest.raises(Unavailable):
        asyncio.run(service.cleanup(receipt.file, dry_run=False))
    assert len(list(folder.iterdir())) == 202
    unexpected.unlink()
    asyncio.run(service.cleanup(receipt.file, dry_run=False))
    assert not folder.exists()
    single = asyncio.run(service.preview_file("sheet", 1))
    assert single.file.endswith(".jpg")
    assert (tmp_path / single.file).read_bytes() == JPEG


def test_browser_folder_refuses_invalid_or_denied_selections(tmp_path):
    session = FolderSession(tmp_path)
    for ids in ((), (SOURCE, SOURCE), tuple(uuid4() for _ in range(201))):
        with pytest.raises(Unavailable):
            asyncio.run(session.service.folder(ids))
    session.allow = False
    with pytest.raises(Unavailable):
        asyncio.run(session.service.folder((SOURCE,)))
    assert not list(tmp_path.iterdir())
