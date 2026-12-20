import hashlib
import json
from uuid import UUID

import httpx
import pytest

from sunhive_immich.adapters import disposable_transfer as transfer
from sunhive_immich.domain.photos import Unavailable

OWNER = UUID(int=8)
OTHER = UUID(int=9)
URL = "http://127.0.0.1:33333/api/"


class Fixture:
    def __init__(self, fault=None):
        self.fault = fault
        self.calls = []
        self.files = transfer._generated()
        self.created = {}

    def __call__(self, request):
        route = request.url.path.removeprefix("/api/")
        self.calls.append(route)
        assert request.headers["accept-encoding"] == "identity"
        if route == "users/me":
            return httpx.Response(
                200, json={"id": str(OTHER if self.fault == "identity" else OWNER)}
            )
        if route == "assets/bulk-upload-check":
            rows = []
            for item in json.loads(request.content)["assets"]:
                name = item["id"]
                assert (
                    item["checksum"]
                    == hashlib.sha1(self.files[name], usedforsecurity=False).hexdigest()
                )
                if name in self.created or self.fault == "existing":
                    asset_id = self.created.get(name, str(OTHER))
                    if self.fault == "wrong_duplicate":
                        asset_id = str(OTHER)
                    rows.append(
                        dict(id=name, action="reject", reason="duplicate", assetId=asset_id)
                    )
                else:
                    rows.append(dict(id=name, action="accept"))
            return httpx.Response(200, json={"results": rows})
        if route == "assets":
            name, data = list(self.files.items())[len(self.created)]
            assert data in request.content and name.encode() in request.content
            aid = str(UUID(int=len(self.created) + 10))
            self.created[name] = aid
            status = "duplicate" if self.fault == "raced" else "created"
            return httpx.Response(201, json={"id": aid, "status": status})
        aid = route.split("/")[1]
        name = next(key for key, value in self.created.items() if value == aid)
        if route == f"assets/{aid}":
            return httpx.Response(
                200,
                json=dict(
                    id=aid,
                    ownerId=str(OTHER if self.fault == "owner" else OWNER),
                    originalFileName=name,
                    type="IMAGE",
                    visibility="timeline",
                    isArchived=False,
                    isTrashed=self.fault == "trashed",
                    isOffline=False,
                ),
            )
        assert route == f"assets/{aid}/original"
        headers = {"content-type": "image/jpeg"}
        if self.fault == "redirect":
            return httpx.Response(302, headers={"location": "https://example.invalid"})
        if self.fault == "stream":
            return httpx.Response(200, headers=headers, stream=httpx.ByteStream(b"x" * 65537))
        data = self.files[name]
        if self.fault == "corrupt":
            data = b"x" + data[1:]
        elif self.fault == "oversize":
            data = b"x" * 65537
        return httpx.Response(200, headers=headers, content=data)

    def run(self, url=URL):
        with httpx.Client(
            base_url=url,
            transport=httpx.MockTransport(self),
            trust_env=False,
            follow_redirects=True,
        ) as client:
            return transfer.generated_roundtrip(client, OWNER)


def test_generated_upload_checks_duplicate_and_original():
    fixture = Fixture()
    assert fixture.run() == fixture.created
    assert len(fixture.created) == 2
    assert fixture.calls.count("assets/bulk-upload-check") == 2
    assert sum(route.endswith("/original") for route in fixture.calls) == 2


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:1234/api/",
        "http://example.invalid:1234/api/",
        "http://127.0.0.1:1234/other/",
    ],
)
def test_refuse_nonfixture_origin_before_identity(url):
    fixture = Fixture()
    with pytest.raises(Unavailable):
        fixture.run(url)
    assert not fixture.calls


@pytest.mark.parametrize(
    "fault", ["identity", "existing", "raced", "wrong_duplicate", "owner", "trashed"]
)
def test_fail_closed_before_original(fault):
    fixture = Fixture(fault)
    with pytest.raises(Unavailable):
        fixture.run()
    assert not any(route.endswith("/original") for route in fixture.calls)
    if fault in {"identity", "existing"}:
        assert not fixture.created


@pytest.mark.parametrize("fault", ["oversize", "stream", "corrupt", "redirect"])
def test_reject_unverified_download(fault):
    fixture = Fixture(fault)
    with pytest.raises(Unavailable):
        fixture.run()
    assert len(fixture.calls) == 7 and fixture.calls[-1].endswith("/original")


def test_reject_oversize_upload_before_duplicate_check(monkeypatch):
    fixture = Fixture()
    monkeypatch.setattr(transfer, "_generated", lambda: {"gold.jpg": b"x" * 65537})
    with pytest.raises(Unavailable):
        fixture.run()
    assert fixture.calls == ["users/me"]
