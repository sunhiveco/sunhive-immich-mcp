"""Generated v4 responses exercise the opt-in adapter, never a network."""

import asyncio
import json
from uuid import uuid4

import httpx
import pytest

from sunhive_immich.adapters.v4.api import Api
from sunhive_immich.adapters.v4.metadata import Metadata
from sunhive_immich.domain.access import Access
from sunhive_immich.domain.operations import Refused
from sunhive_immich.domain.photos import Unavailable
from sunhive_immich.domain.writes import Intent

OWNER, A, B, TAG, PERSON, STACK = [uuid4() for _ in range(6)]


class Fixture:
    def __init__(self):
        self.assets = {
            str(uid): dict(
                id=str(uid),
                ownerId=str(OWNER),
                isTrashed=False,
                isFavorite=False,
                visibility="timeline",
                type="IMAGE",
                isOffline=False,
                stack=None,
                tags=[],
                fileCreatedAt="2024-01-01T00:00:00Z",
                exifInfo=dict(description="Demo", rating=4),
            )
            for uid in (A, B)
        }
        self.person = dict(id=str(PERSON), name="Demo", sharedBy=[], sharedWith=[], otherPeople=[])
        self.tag = dict(id=str(TAG), name="Demo")
        self.all_tags = [self.tag]
        self.albums = []
        self.days = 7
        self.writes = []
        self.reject = False
        self.no_effect = False

    def handle(self, req):
        path = req.url.path.removeprefix("/api/")
        uid = path.split("/")[-1]
        if req.method == "GET":
            if path == "albums":
                assert req.url.params["assetId"] in self.assets
                return httpx.Response(200, json=self.albums)
            if path.startswith("assets/"):
                return httpx.Response(200, json=self.assets[uid])
            result = {
                "tags": self.all_tags,
                f"people/{B}": {**self.person, "id": str(B)},
                "server/features": {"trash": True},
                "server/config": {"trashDays": self.days},
                f"people/{PERSON}": self.person,
                f"tags/{TAG}": self.tag,
                f"stacks/{STACK}": dict(
                    id=str(STACK), primaryAssetId=str(A), assets=list(self.assets.values())
                ),
            }[path]
            return httpx.Response(200, json=result)
        body = json.loads(req.content) if req.content else None
        self.writes.append((req.method, path, body))
        if path in {"tags", f"tags/{TAG}"}:
            if req.method == "DELETE":
                self.all_tags.clear()
                return httpx.Response(204)
            self.tag.update(body)
            return httpx.Response(200, json=self.tag)
        if path == "people/merge":
            return httpx.Response(200, json=[{"id": str(B), "success": True}])
        if path == f"assets/{A}":
            if not self.no_effect:
                row = self.assets[uid]
                for key, value in body.items():
                    if key == "dateTimeOriginal":
                        row["fileCreatedAt"] = value
                    else:
                        (row if key in row else row["exifInfo"])[key] = value
            return httpx.Response(200, json=self.assets[uid])
        if path in ("assets", "trash/restore/assets"):
            for key in body["ids"]:
                self.assets[key]["isTrashed"] = path == "assets"
            if path == "assets":
                return httpx.Response(204)
            return httpx.Response(200, json={"count": len(body["ids"])})
        if path == "assets/jobs":
            return httpx.Response(204)
        if path == "stacks":
            return httpx.Response(201, json={"id": str(STACK)})
        if path == f"tags/{TAG}/assets":
            self.assets[str(A)]["tags"] = [self.tag]
            return httpx.Response(200, json=[{"id": str(A), "success": not self.reject}])
        if path == f"people/{PERSON}":
            self.person.update(body)
            return httpx.Response(200, json=self.person)
        raise AssertionError("unexpected route")

    async def execute(self, intent):
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(self.handle), base_url="https://demo.invalid/api/"
        ) as client:

            async def current():
                return Access(
                    OWNER,
                    False,
                    frozenset(),
                    frozenset(),
                    (TAG, Metadata.grants[intent.action], "1"),
                )

            adapter = Metadata(Api(client, OWNER, current, await current()))
            await adapter.inspect(intent)
            result = await adapter.apply(intent)
            with pytest.raises(Refused):
                await adapter.apply(intent)
            return result


@pytest.mark.parametrize(
    "action,value,expected",
    [
        ("favorite", "true", {"isFavorite": True}),
        ("rating", "clear", {"rating": None}),
        ("append_caption", " scene", {"description": "Demo scene"}),
        ("caption", "", {"description": None}),
        ("archive", "", {"visibility": "archive"}),
        ("location", "20,-83", {"latitude": 20.0, "longitude": -83.0}),
        ("shift_seconds", "60", {"dateTimeOriginal": "2024-01-01T00:01:00.000+00:00"}),
    ],
)
def test_patch_only_requested_fields(action, value, expected):
    fixture = Fixture()
    asyncio.run(fixture.execute(Intent(action, A, value=value)))
    assert fixture.writes == [("PATCH", f"assets/{A}", expected)]


def test_reviewed_trash_and_restore_never_force():
    fixture = Fixture()
    for action in ("trash", "restore"):
        asyncio.run(fixture.execute(Intent(action, ids=(A,))))
    assert fixture.writes == [
        ("DELETE", "assets", {"ids": [str(A)], "force": False}),
        ("POST", "trash/restore/assets", {"ids": [str(A)]}),
    ]


@pytest.mark.parametrize(
    "intent",
    [
        Intent("create_tag", value="Travel"),
        Intent("rename_tag", TAG, value="Hills"),
        Intent("tag_color", TAG, value="#f00"),
        Intent("delete_tag", TAG),
        Intent("merge_people", ids=(PERSON, B)),
        Intent("tag", TAG, (A,)),
        Intent("stack", ids=(A, B)),
        Intent("rename_person", PERSON, value="Alex"),
        Intent("reprocess", ids=(A,), value="refresh-metadata"),
    ],
)
def test_readback_or_queue_acknowledgement(intent):
    fixture = Fixture()
    assert asyncio.run(fixture.execute(intent))
    assert len(fixture.writes) == 1


@pytest.mark.parametrize(
    "fault",
    ["owner", "shared", "stack", "retention", "person", "bad_rating", "extra", "location", "merge"],
)
def test_unsafe_metadata_never_dispatched(fault):
    fixture = Fixture()
    intent = Intent("trash", ids=(A,))
    if fault == "owner":
        fixture.assets[str(A)]["ownerId"] = str(B)
    if fault == "shared":
        fixture.albums = [{"shared": True}]
    if fault == "stack":
        intent = Intent("stack", ids=(A, B))
        fixture.assets[str(B)]["stack"] = {"id": str(STACK)}
    if fault == "retention":
        fixture.days = 0
    if fault == "person":
        intent = Intent("hide_person", PERSON, value="true")
        fixture.person["sharedWith"] = [{"id": str(B)}]
    if fault == "merge":
        intent = Intent("merge_people", ids=(PERSON, B))
        fixture.person["otherPeople"] = [{"sharedById": str(B)}]
    if fault == "bad_rating":
        intent = Intent("rating", A, value="0")
    if fault == "extra":
        intent = Intent("archive", A, value="hidden")
    if fault == "location":
        intent = Intent("location", A, value="nan,9")
    with pytest.raises((Refused, Unavailable)):
        asyncio.run(fixture.execute(intent))
    assert fixture.writes == []


@pytest.mark.parametrize("intent", [Intent("tag", TAG, (A,)), Intent("favorite", A, value="true")])
def test_unconfirmed_effect_is_uncertain(intent):
    fixture = Fixture()
    fixture.reject = fixture.no_effect = True
    with pytest.raises(Unavailable):
        asyncio.run(fixture.execute(intent))
    assert len(fixture.writes) == 1


def test_reject_deleting_tag_with_children():
    fixture = Fixture()
    fixture.all_tags.append({"id": str(B), "parentId": str(TAG)})
    with pytest.raises(Refused):
        asyncio.run(fixture.execute(Intent("delete_tag", TAG)))
    assert fixture.writes == []
