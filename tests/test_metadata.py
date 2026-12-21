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
        self.tag = dict(id=str(TAG), name="Demo", value="Demo")
        self.person["isHidden"] = False
        self.people = [[self.person]]
        self.faces = [{"id": str(uuid4()), "person": self.person}]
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
            if path == "people":
                assert req.url.params["withHidden"] == "false"
                assert "name" not in req.url.params
                page = int(req.url.params["page"])
                return httpx.Response(
                    200,
                    json={
                        "people": self.people[page - 1],
                        "hasNextPage": page < len(self.people),
                    },
                )
            if path == "albums":
                assert req.url.params["assetId"] in self.assets
                return httpx.Response(200, json=self.albums)
            if path.startswith("assets/"):
                return httpx.Response(200, json=self.assets[uid])
            if path.endswith("/statistics"):
                return httpx.Response(200, json={"assets": 1})
            if path == "faces":
                return httpx.Response(200, json=self.faces)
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
        if path == "tags" and req.method == "PUT":
            row = dict(id=str(uuid4()), name="Trip", value="Demo/Trip", parentId=str(TAG))
            self.all_tags.append(row)
            return httpx.Response(200, json=[row])
        if path == "tags/assets":
            for aid in body["assetIds"]:
                self.assets[aid]["tags"] = self.all_tags if req.method == "PUT" else []
            return httpx.Response(200, json={"count": len(body["assetIds"])})
        if path == f"people/{PERSON}/reassign":
            self.faces[0]["person"] = self.person
            return httpx.Response(200, json=[self.person])
        if path in {"tags", f"tags/{TAG}"}:
            if req.method == "DELETE":
                self.all_tags.clear()
                return httpx.Response(204)
            self.tag.update(body)
            return httpx.Response(200, json=self.tag)
        if path == "people/merge":
            return httpx.Response(200, json=[{"id": str(B), "success": True}])
        if path == "assets" and req.method == "PATCH":
            assert body["ids"] == [str(A)]
            self.assets[str(A)]["exifInfo"]["timeZone"] = body["timeZone"]
            return httpx.Response(204)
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
            self.assets[str(A)]["tags"] = [self.tag] if req.method == "PUT" else []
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


def test_hierarchical_assignment_and_verified_removal():
    async def run():
        fixture = Fixture()
        await fixture.execute(Intent("tag_paths", value='["Demo/Trip"]'))
        assert len(fixture.all_tags) == 2
        for action in ("tag_many", "untag_many"):
            await fixture.execute(Intent(action, ids=(A, B), value='["Demo","Demo/Trip"]'))
            for row in fixture.assets.values():
                assert len(row["tags"]) == (2 if action == "tag_many" else 0)
        for action in ("tag", "untag"):
            await fixture.execute(Intent(action, TAG, (A,)))
        assert not fixture.assets[str(A)]["tags"]

    asyncio.run(run())


def test_representative_and_reassign_verify_exact_face():
    async def run():
        fixture = Fixture()
        await fixture.execute(Intent("person_face", PERSON, (A,)))
        assert fixture.writes[-1][-1] == {"featureFaceAssetId": str(A)}
        fixture.faces[0]["person"] = {**fixture.person, "id": str(B)}
        await fixture.execute(Intent("reassign_face", PERSON, (A,), related=B))
        assert fixture.writes[-1][-1] == {"data": [{"personId": str(B), "assetId": str(A)}]}
        fixture.faces.append({"person": fixture.person, "id": str(uuid4())})
        with pytest.raises(Refused):
            await fixture.execute(Intent("person_face", PERSON, (A,)))
        assert len(fixture.writes) == 2

    asyncio.run(run())


@pytest.mark.parametrize(
    "action,value",
    [
        ("update_metadata", '{"caption":"a","caption":"b"}'),
        ("update_metadata", '{"archive":"","unarchive":""}'),
        ("update_metadata", '{"isFavorite":true}'),
        ("update_metadata", '{"trash":""}'),
        ("timezone", "../UTC"),
    ],
)
def test_invalid_fields_fail_before_dispatch(action, value):
    fixture = Fixture()
    with pytest.raises(Refused):
        asyncio.run(fixture.execute(Intent(action, A, value=value)))
    assert not fixture.writes


def test_validated_timezone_and_all_job_types():
    async def run():
        fixture = Fixture()
        await fixture.execute(Intent("timezone", A, value="UTC"))
        assert fixture.writes[-1] == ("PATCH", "assets", {"ids": [str(A)], "timeZone": "UTC"})
        for name in (
            "regenerate-thumbnail",
            "refresh-faces",
            "refresh-metadata",
            "transcode-video",
        ):
            if name == "transcode-video":
                with pytest.raises(Refused):
                    await fixture.execute(Intent("reprocess", ids=(A,), value=name))
                fixture.assets[str(A)]["type"] = "VIDEO"
            result = await fixture.execute(Intent("reprocess", ids=(A,), value=name))
            assert result["queued"] == 1 and fixture.writes[-1][-1]["name"] == name

    asyncio.run(run())


@pytest.mark.parametrize("stale", [True, False])
def test_reviewed_compound_undo_requires_unchanged_asset(stale):
    from sunhive_immich.application.operations import Operations
    from sunhive_immich.application.writes import Writer
    from sunhive_immich.domain.operations import Actor, Outcome

    class Reviewer:
        count = 0

        async def confirm(self, plan):
            self.count += 1
            return True

    async def run():
        fixture = Fixture()
        actor = Actor(OWNER, uuid4())
        reviewer = Reviewer()
        actions = frozenset({"update_metadata", "metadata_undo", "favorite", "rating", "caption"})
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(fixture.handle), base_url="https://demo.invalid/api/"
        ) as client:

            async def current():
                return Access(
                    OWNER,
                    False,
                    frozenset(),
                    frozenset(),
                    (TAG, Metadata.grants["update_metadata"], "1"),
                )

            api = Api(client, OWNER, current, await current())
            writer = Writer(actor, (Metadata(api),), actions, api.require)
            ops = Operations(actor, writer, reviewer)
            with pytest.raises(Refused):
                writer.stage(Intent("update_metadata", A, value='{"archive":""}'))
            change = writer.stage(
                Intent(
                    "update_metadata",
                    A,
                    value='{"favorite":"true","caption":"new","rating":"clear"}',
                )
            )
            plan = await ops.preview((change,))
            assert plan.steps[0].reversible
            assert (await ops.execute(plan.id)).outcome == Outcome.COMPLETE
            assert fixture.writes[-1][-1] == {
                "isFavorite": True,
                "description": "new",
                "rating": None,
            }
            if stale:
                fixture.assets[str(A)]["exifInfo"]["description"] = "someone else"
                with pytest.raises(Refused):
                    await ops.preview_undo(plan.id)
                assert reviewer.count == 1
            else:
                inverse = await ops.preview_undo(plan.id)
                assert (await ops.execute(inverse.id)).outcome == Outcome.COMPLETE
                assert fixture.writes[-1][-1] == {
                    "isFavorite": False,
                    "description": "Demo",
                    "rating": 4,
                }
                assert reviewer.count == 2
            with pytest.raises(Refused):
                await ops.preview_undo(plan.id)

    asyncio.run(run())


@pytest.mark.parametrize(
    "action,limit",
    [
        ("tag", 1000),
        ("untag", 1000),
        ("tag_many", 1000),
        ("untag_many", 1000),
        ("reprocess", 500),
        ("trash", 25),
        ("restore", 25),
        ("stack", 25),
        ("merge_people", 25),
    ],
)
def test_action_specific_limits_cover_intent_and_inspection(action, limit):
    from sunhive_immich.domain.metadata import arguments

    ids = tuple(uuid4() for _ in range(limit))
    target = TAG if action in {"tag", "untag"} else None
    value = (
        '["Demo"]' if action.endswith("_many") else "refresh-faces" if action == "reprocess" else ""
    )
    intent = Intent(action, target, ids, value)
    assert intent.change(OWNER).target == (target or OWNER)
    arguments(action, target=target is not None, count=limit, related=False, value=value)
    with pytest.raises(Refused):
        Intent(action, target, (*ids, uuid4()), value)
    with pytest.raises(Refused):
        arguments(action, target=target is not None, count=limit + 1, related=False, value=value)
    with pytest.raises(Refused):
        Intent(action, target, (ids[0], ids[0]), value)


def test_rename_detects_normalized_collision_on_later_page():
    fixture = Fixture()
    fixture.people.append([{**fixture.person, "id": str(B), "name": "  ＡLEX  "}])
    with pytest.raises(Refused):
        asyncio.run(fixture.execute(Intent("rename_person", PERSON, value="Alex")))
    assert not fixture.writes


def test_rename_refuses_repeated_page_but_allows_current_person():
    fixture = Fixture()
    fixture.people.append([fixture.person])
    with pytest.raises(Refused):
        asyncio.run(fixture.execute(Intent("rename_person", PERSON, value="Alex")))
    assert not fixture.writes
    fixture.people = [[fixture.person]]
    asyncio.run(fixture.execute(Intent("rename_person", PERSON, value="DEMO")))
    assert len(fixture.writes) == 1
