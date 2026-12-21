"""Immich v4 tag, person and stack routes and response checks."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sunhive_immich.adapters.v4.api import Api
from sunhive_immich.domain import metadata as rules
from sunhive_immich.domain.collections import normalized
from sunhive_immich.domain.operations import Refused
from sunhive_immich.domain.writes import Intent, fingerprint

Row = dict[str, Any]


@dataclass(frozen=True, slots=True)
class Request:
    method: str
    path: str
    body: Row | None
    snapshot: object
    check: UUID | tuple[int, ...] | None = None


def record(value: object, uid: UUID | None = None) -> Row:
    if not isinstance(value, dict) or (uid is not None and value.get("id") != str(uid)):
        raise Refused
    return value


def identity(row: Row) -> UUID:
    raw = row.get("id")
    if not isinstance(raw, str):
        raise Refused
    uid = UUID(raw)
    if uid.version != 4:
        raise Refused
    return uid


def members(value: object) -> set[UUID]:
    if not isinstance(value, list):
        raise Refused
    ids = {identity(record(row)) for row in value}
    if len(ids) != len(value):
        raise Refused
    return ids


def matches(row: Row, body: Row) -> None:
    if any(k not in row or type(row[k]) is not type(v) or row[k] != v for k, v in body.items()):
        raise Refused


def bulk(result: object, ids: tuple[UUID, ...], *, merge: bool = False) -> None:
    found = members(result)
    if found != set(ids) and not (merge and found == set(ids[1:])):
        raise Refused
    if not isinstance(result, list) or any(
        r.get("success") is not True or r.get("error") for r in result
    ):
        raise Refused


async def _paths(api: Api) -> dict[str, UUID]:
    rows = await api.request("GET", "tags")
    members(rows)
    by_path: dict[str, UUID] = {}
    for row in rows:
        path = row["value"]
        if not isinstance(path, str) or not path or path in by_path:
            raise Refused
        by_path[path] = identity(row)
    for row in rows:
        parent, _, name = row["value"].rpartition("/")
        if name != row["name"] or (parent and parent not in by_path):
            raise Refused
        if row.get("parentId") != (str(by_path[parent]) if parent else None):
            raise Refused
    return by_path


async def _tag_revisions(
    api: Api, assets: tuple[UUID, ...], tags: list[UUID], adding: bool
) -> list[str]:
    # Keep one response at a time when inspecting up to 1,000 owned assets.
    revisions: list[str] = []
    for aid in assets:
        asset = await api.asset(aid)
        current = members(asset.get("tags"))
        if any((uid in current) == adding for uid in tags):
            raise Refused
        revisions.append(fingerprint(asset))
    return revisions


async def _tag_set(api: Api, i: Intent) -> Request:
    paths = rules.tag_paths(i.value)
    by_path = await _paths(api)
    if i.action == "tag_paths":
        return Request("PUT", "tags", {"tags": list(paths)}, by_path)
    ids = [by_path[p] for p in paths]
    adding = i.action == "tag_many"
    assets = await _tag_revisions(api, i.ids, ids, adding)
    return Request(
        "PUT" if adding else "DELETE",
        "tags/assets",
        {"assetIds": list(map(str, i.ids)), "tagIds": list(map(str, ids))},
        [by_path, assets],
    )


async def _verify_tag_set(api: Api, i: Intent, request: Request, result: object) -> Row:
    paths = rules.tag_paths(i.value)
    by_path = await _paths(api)
    ids = [by_path[path] for path in paths]
    if i.action == "tag_paths":
        if not set(ids) <= members(result):
            raise Refused
        return {"tag_ids": list(map(str, ids))}
    if (
        request.body is None
        or list(map(str, ids)) != request.body["tagIds"]
        or type(record(result).get("count")) is not int
    ):
        raise Refused
    for aid in i.ids:
        current = members((await api.asset(aid)).get("tags"))
        if any((uid in current) != (i.action == "tag_many") for uid in ids):
            raise Refused
    return {"updated": len(i.ids), "tags": len(ids)}


async def tag_request(api: Api, i: Intent) -> Request:
    if i.action in {"tag_paths", "tag_many", "untag_many"}:
        return await _tag_set(api, i)
    if i.action == "create_tag":
        body: Row = {"name": rules.tag_name(i.value)}
        parent = None
        if i.related:
            parent = record(await api.request("GET", f"tags/{i.related}"), i.related)
            body["parentId"] = str(i.related)
        return Request("POST", "tags", body, parent)
    if i.target is None:
        raise Refused
    path = f"tags/{i.target}"
    tag = record(await api.request("GET", path), i.target)
    if i.action in {"tag", "untag"}:
        adding = i.action == "tag"
        assets = await _tag_revisions(api, i.ids, [i.target], adding)
        return Request(
            "PUT" if adding else "DELETE",
            path + "/assets",
            {"ids": list(map(str, i.ids))},
            [tag, assets],
        )
    if i.action in {"delete_tag", "rename_tag"}:
        # A subtree rename or delete could silently affect unreviewed descendants.
        tags = await api.request("GET", "tags")
        if i.target not in members(tags) or any(r.get("parentId") == str(i.target) for r in tags):
            raise Refused
        if i.action == "delete_tag":
            return Request("DELETE", path, None, tag)
        body = {"name": rules.tag_name(i.value)}
    elif i.action == "tag_color":
        body = {"color": rules.color(i.value)}
    else:
        raise Refused
    return Request("PATCH", path, body, tag)


async def verify_tag(api: Api, i: Intent, request: Request, result: object) -> Row:
    if i.action in {"tag_paths", "tag_many", "untag_many"}:
        return await _verify_tag_set(api, i, request, result)
    if i.action in {"tag", "untag"}:
        bulk(result, i.ids)
        for uid in i.ids:
            tags = members((await api.asset(uid)).get("tags"))
            if (i.target in tags) != (i.action == "tag"):
                raise Refused
        return {"updated": len(i.ids)}
    if i.action == "delete_tag":
        if result is not None or i.target in members(await api.request("GET", "tags")):
            raise Refused
        return {"deleted": True}
    uid = identity(record(result, i.target))
    tag = record(await api.request("GET", f"tags/{uid}"), uid)
    body = request.body or {}
    if body == {"color": None} and "color" not in tag:
        tag = {**tag, "color": None}
    matches(tag, body)
    if i.action == "create_tag" and i.related is None and tag.get("parentId") is not None:
        raise Refused
    return {"tag_id": str(uid)}


def private_person(raw: object, uid: UUID) -> Row:
    person = record(raw, uid)
    if any(person.get(k) != [] for k in ("otherPeople", "sharedBy", "sharedWith")):
        raise Refused
    return person


async def _face(api: Api, aid: UUID, source: UUID, exclude: UUID | None = None) -> UUID:
    faces = await api.request("GET", "faces", params={"id": str(aid)})
    members(faces)
    found = []
    for face in faces:
        if face["person"] is None:
            continue
        person = record(face["person"])
        uid = identity(person)
        if uid == exclude:
            raise Refused
        if uid == source:
            private_person(person, source)
            found.append(identity(face))
    if len(found) != 1:
        raise Refused
    return found[0]


async def _statistics(api: Api, uid: UUID) -> int:
    count = record(await api.request("GET", f"people/{uid}/statistics"))["assets"]
    if type(count) is not int or count < 0:
        raise Refused
    return count


async def _check_name(api: Api, target: UUID, proposed: str) -> None:
    # Do not put a proposed name in a URL or request access to hidden people.
    wanted = normalized(proposed)
    seen: set[UUID] = set()
    for page in range(1, 9):
        response = record(
            await api.request(
                "GET", "people", params={"page": str(page), "size": "250", "withHidden": "false"}
            )
        )
        rows = response["people"]
        ids = members(rows)
        more = response.get("hasNextPage", len(ids) == 250)
        if seen & ids or len(ids) > 250 or type(more) is not bool or (more and not ids):
            raise Refused
        seen.update(ids)
        for row in rows:
            name = row["name"]
            if name is not None and (
                not isinstance(name, str)
                or (identity(row) != target and normalized(name) == wanted)
            ):
                raise Refused
        if not more:
            return
    raise Refused


async def person_request(api: Api, i: Intent) -> Request:
    if i.action == "merge_people":
        people = [private_person(await api.request("GET", f"people/{uid}"), uid) for uid in i.ids]
        sizes = [await _statistics(api, uid) for uid in i.ids]
        return Request(
            "POST", "people/merge", {"ids": list(map(str, i.ids))}, [people, sizes], tuple(sizes)
        )
    if i.target is None:
        raise Refused
    path = f"people/{i.target}"
    person = private_person(await api.request("GET", path), i.target)
    body: Row
    match i.action:
        case "person_face" | "reassign_face":
            aid = i.ids[0]
            asset = await api.asset(aid)
            if (
                asset["type"] != "IMAGE"
                or asset["visibility"] != "timeline"
                or person.get("isHidden") is not False
            ):
                raise Refused
            if i.action == "person_face":
                face = await _face(api, aid, i.target)
                return Request(
                    "PATCH",
                    path,
                    {"featureFaceAssetId": str(aid)},
                    [person, asset, str(face)],
                    face,
                )
            if i.related is None or i.related == i.target:
                raise Refused
            source = private_person(await api.request("GET", f"people/{i.related}"), i.related)
            if source.get("isHidden") is not False:
                raise Refused
            face = await _face(api, aid, i.related, i.target)
            return Request(
                "PUT",
                path + "/reassign",
                {"data": [{"assetId": str(aid), "personId": str(i.related)}]},
                [source, person, asset, str(face)],
                face,
            )
        case "rename_person":
            proposed = rules.label(i.value) if i.value else None
            if proposed:
                await _check_name(api, i.target, proposed)
            body = {"name": proposed}
        case "favorite_person":
            body = {"isFavorite": rules.boolean(i.value)}
        case "hide_person":
            body = {"isHidden": rules.boolean(i.value)}
        case "person_color":
            body = {"color": rules.color(i.value)}
        case "person_birthday":
            birthday = rules.birthday(i.value)
            body = {"birthDate": birthday.isoformat() if birthday else None}
        case _:
            raise Refused
    return Request("PATCH", path, body, person)


async def verify_person(api: Api, i: Intent, request: Request, result: object) -> Row:
    if i.action == "merge_people":
        bulk(result, i.ids, merge=True)
        private_person(await api.request("GET", f"people/{i.ids[0]}"), i.ids[0])
        count = await _statistics(api, i.ids[0])
        if not isinstance(request.check, tuple) or not max(request.check) <= count <= sum(
            request.check
        ):
            raise Refused
        return {"merge_acknowledged": len(i.ids), "survivor_assets": count}
    if i.target is None:
        raise Refused
    if i.action in {"person_face", "reassign_face"}:
        if i.action == "person_face":
            private_person(result, i.target)
        elif not isinstance(result, list) or len(result) != 1:
            raise Refused
        else:
            private_person(result[0], i.target)
        private_person(await api.request("GET", f"people/{i.target}"), i.target)
        await api.asset(i.ids[0])
        if await _face(api, i.ids[0], i.target, i.related) != request.check:
            raise Refused
        return {
            "person_id": str(i.target),
            "face_verified": True,
            "thumbnail_selection_acknowledged": i.action == "person_face",
        }
    private_person(result, i.target)
    person = private_person(await api.request("GET", request.path), i.target)
    body = request.body or {}
    if body == {"color": None} and "color" not in person:
        person = {**person, "color": None}
    if body == {"name": None} and person.get("name") == "":
        person = {**person, "name": None}
    matches(person, body)
    return {"person_id": str(i.target)}


def stack_members(row: Row, ids: tuple[UUID, ...]) -> None:
    if members(row.get("assets")) != set(ids) or row.get("primaryAssetId") not in set(
        map(str, ids)
    ):
        raise Refused


async def stack_request(api: Api, i: Intent) -> Request:
    assets = [await api.asset(uid) for uid in i.ids]
    if i.action == "stack":
        if any("stack" not in a or a["stack"] is not None for a in assets):
            raise Refused
        return Request("POST", "stacks", {"assetIds": list(map(str, i.ids))}, assets)
    if i.target is None:
        raise Refused
    path = f"stacks/{i.target}"
    stack = record(await api.request("GET", path), i.target)
    stack_members(stack, i.ids)
    for a in assets:
        record(a.get("stack"), i.target)
    snapshot = [stack, assets]
    if i.action == "unstack":
        return Request("DELETE", path, None, snapshot)
    if i.related not in i.ids or stack["primaryAssetId"] == str(i.related):
        raise Refused
    if i.action == "stack_primary":
        return Request("PATCH", path, {"primaryAssetId": str(i.related)}, snapshot)
    if i.action == "stack_remove" and len(i.ids) > 2:
        return Request("DELETE", path + f"/assets/{i.related}", None, snapshot)
    raise Refused


async def verify_stack(api: Api, i: Intent, request: Request, result: object) -> Row:
    if request.method == "DELETE":
        if result is not None or i.target is None:
            raise Refused
        for uid in i.ids:
            if i.action == "unstack" or uid == i.related:
                asset = await api.asset(uid)
                if "stack" not in asset or asset["stack"] is not None:
                    raise Refused
        if i.action == "unstack":
            return {"unstacked": len(i.ids)}
        sid = i.target
    else:
        sid = identity(record(result, i.target))
    current = record(await api.request("GET", f"stacks/{sid}"), sid)
    remaining = tuple(uid for uid in i.ids if i.action != "stack_remove" or uid != i.related)
    stack_members(current, remaining)
    if i.action != "stack_remove" and current["primaryAssetId"] != str(i.related or i.ids[0]):
        raise Refused
    return {"stack_id": str(sid), "members": len(remaining)}
