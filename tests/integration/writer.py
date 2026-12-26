"""Exercise configured writes against the ephemeral loopback service only."""

import asyncio
import base64
import hashlib
import io
from datetime import datetime
from uuid import UUID

from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import ImageContent, TextContent
from PIL import Image
from runner import require_blacksmith

from sunhive_immich.adapters.profile import WriterProfile, WriterSettings
from sunhive_immich.adapters.restricted import restricted_client
from sunhive_immich.bootstrap import writer_server


class FixtureReviewer:
    def __init__(self, owner):
        self.owner = owner
        self.calls = 0

    async def confirm(self, plan):
        require_blacksmith()
        assert plan.actor.owner == self.owner
        self.calls += 1
        return True


async def verify_writer(path, secret, image_id, asset):
    require_blacksmith()
    from sunhive_immich.adapters.profile import Profile

    parent = Profile.parse(path.read_bytes())
    assert parent.host is None and parent.allow_admin
    workspace = path.parent / "exports"
    workspace.mkdir(mode=0o700)
    policy = WriterSettings(
        owned_library=True,
        uploads=True,
        private_metadata=True,
        durable_staging=True,
        downloads=True,
        directory=workspace,
        renderer_image=image_id,
        actions={
            "favorite",
            "metadata_undo",
            "album_create",
            "album_rename",
            "album_remove",
            "album_add",
            "album_delete",
        },
    )
    config = WriterProfile(**parent.model_dump(), writer=policy)
    reviewer = FixtureReviewer(parent.owner)
    async with restricted_client(
        parent.port, parent.ca_file, secret, identity_only=False, writer=True
    ) as client:
        before = await client.get(f"assets/{asset}/original")
        before.raise_for_status()
        before_metadata = await client.get(f"assets/{asset}")
        before_metadata.raise_for_status()
        source_time = datetime.fromisoformat(before_metadata.json()["fileCreatedAt"])

        buffer = io.BytesIO()
        Image.new("RGB", (103, 79), "royalblue").save(buffer, format="PNG")
        client_output = buffer.getvalue()
        reads = 0

        async def fixture_attachment(actor, file_id, download_url):
            nonlocal reads
            require_blacksmith()
            assert actor.owner == parent.owner
            assert file_id == "generated-fixture-result"
            assert download_url == "https://attachments.example.test/files/generated?token=fixture"
            reads += 1
            return client_output

        app = await writer_server(client, config, reviewer)
        async with create_connected_server_and_client_session(app) as session:

            async def change(action, **args):
                preview = await session.call_tool("operation_preview", {"action": action, **args})
                assert not preview.isError, ("preview", action)
                plan = {"plan_id": preview.structuredContent["plan_id"]}
                result = await session.call_tool("operation_execute", plan)
                assert not result.isError, ("execute", action)
                assert result.structuredContent["outcome"] == "complete", (
                    action,
                    result.structuredContent["outcome"],
                )
                assert (await session.call_tool("operation_execute", plan)).isError
                return result.structuredContent["result"]

            async def read(name, **kwargs):
                reply = await session.call_tool(name, kwargs)
                assert not reply.isError, name
                return reply.structuredContent

            assert (await read("library_server"))["version"] == "4.0.0"
            assert (await read("library_counts", group_by="total"))["count"] > 0
            assert (await read("library_counts", group_by="month"))["count"] > 0
            await read("library_memories")
            await read("library_duplicates")
            await read("library_stacks")
            await read("asset_metadata", asset_id=asset, include_ocr=True, include_metadata=True)
            selected = await read("asset_lookup", asset_ids=[asset])
            await read("asset_contact_sheet", sheet=selected["sheet"], columns=1, tile_px=140)
            await read("asset_view", asset_ids=[asset], size="thumbnail")
            await read("library_largest", limit=5)
            print(
                "Verified v4 report endpoints, sensitive fields, worker grid and thumbnails",
                flush=True,
            )
            await change("favorite", target=asset, value="true")
            await change("favorite", target=asset, value="false")
            row = await change(
                "album_create", value="Writer generated private album", asset_ids=[asset]
            )
            uid = str(UUID(row["album_id"]))
            await change("album_rename", target=uid, value="Writer renamed")
            await change("album_remove", target=uid, asset_ids=[asset])
            await change("album_add", target=uid, asset_ids=[asset])
            await change("album_delete", target=uid)
            assert reviewer.calls == 7
            print(
                "Verified seven reviewed writer operations, post-state checks and replay rejection"
            )
            buffer = io.BytesIO()
            Image.new("RGB", (84, 98), "purple").save(buffer, format="JPEG")
            raw = buffer.getvalue()
            for expected in ("created", "duplicate"):
                start = await session.call_tool(
                    "transfer_begin", {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
                )
                assert not start.isError
                handle = start.structuredContent["handle"]
                chunk = await session.call_tool(
                    "transfer_chunk",
                    {"handle": handle, "offset": 0, "data": base64.b64encode(raw).decode()},
                )
                assert not chunk.isError
                published = await session.call_tool("transfer_upload", {"handles": [handle]})
                assert not published.isError
                status = published.structuredContent["results"][0]["status"]
                assert status == expected, (status, expected)
            assert reviewer.calls == 9
            print("Verified reviewed upload, original verification and duplicate handling")

        app = await writer_server(
            client, config, reviewer, attachment=fixture_attachment, edit_only=True
        )
        async with create_connected_server_and_client_session(app) as session:
            names = {tool.name for tool in (await session.list_tools()).tools}
            assert {"search_photos", "edit_prepare", "edit_receive", "version_publish"} <= names
            assert "operation_execute" not in names and "transfer_upload" not in names
            forbidden = await session.call_tool("transfer_upload", {"handles": ["no-handle"]})
            assert forbidden.isError
            selected_reply = await session.call_tool("asset_lookup", {"asset_ids": [asset]})
            assert not selected_reply.isError
            derived_id = await verify_client_edit(
                session,
                selected_reply.structuredContent["sheet"],
                asset,
                source_time,
                client_output,
                reads=lambda: reads,
            )
            assert reviewer.calls == 11

        restarted = await writer_server(
            client, config, reviewer, attachment=fixture_attachment, edit_only=True
        )
        async with create_connected_server_and_client_session(restarted) as session:
            receipt = await session.call_tool("version_source", {"derived": derived_id})
            assert not receipt.isError
            assert receipt.structuredContent["publication"]["source"] == asset
        for _ in range(30):
            derived = await client.get(f"assets/{derived_id}")
            derived.raise_for_status()
            if derived.json().get("hasMetadata") is True:
                break
            await asyncio.sleep(1)
        else:
            raise RuntimeError("Fixture version metadata indexing did not complete")
        assert datetime.fromisoformat(derived.json()["fileCreatedAt"]) == source_time
        original = await client.get(f"assets/{asset}/original")
        original.raise_for_status()
        assert original.content == before.content
        print("Verified linked receipt after a new MCP session, capture time and original bytes")

        async def authorize_management():
            require_blacksmith()

        managed_policy = policy.model_copy(update={"actions": policy.actions | {"archive"}})
        managed_profile = config.model_copy(update={"writer": managed_policy})
        managed = await writer_server(
            client,
            managed_profile,
            reviewer,
            edit_only=True,
            remote_edits=False,
            remote_groups=frozenset({"albums", "assets", "metadata"}),
            authorize_manage=authorize_management,
        )
        async with create_connected_server_and_client_session(managed) as session:
            names = {tool.name for tool in (await session.list_tools()).tools}
            assert {"album_list", "album_details", "asset_view", "operation_execute"} <= names
            assert {"edit_prepare", "transfer_upload"}.isdisjoint(names)
            operations = (
                {"action": "album_create", "value": "Remote fixture", "asset_ids": [asset]},
                {"action": "favorite", "target": asset, "value": "true"},
                {"action": "archive", "target": asset},
            )
            for args in operations:
                plan = await session.call_tool("operation_preview", args)
                assert not plan.isError, args["action"]
                result = await session.call_tool(
                    "operation_execute", {"plan_id": plan.structuredContent["plan_id"]}
                )
                assert not result.isError, args["action"]
                assert result.structuredContent["outcome"] == "complete", args["action"]
            assert reviewer.calls == 14
            print("Verified reviewed remote tool groups for private albums, assets and metadata")


async def verify_client_edit(session, sheet, source, source_time, client_output, *, reads):
    """Simulate a host attachment. The publishing and reads go through SunHive MCP."""
    selection = {"sheet": sheet, "number": 1}
    prepared = await session.call_tool("edit_prepare", selection)
    assert not prepared.isError
    assert any(isinstance(item, ImageContent) for item in prepared.content)
    ticket = next(
        item.text.removeprefix("Edit ticket: ")
        for item in prepared.content
        if isinstance(item, TextContent) and item.text.startswith("Edit ticket: ")
    )
    UUID(ticket)
    arguments = {
        "ticket": ticket,
        "file": {
            "file_id": "generated-fixture-result",
            "download_url": "https://attachments.example.test/files/generated?token=fixture",
        },
    }
    incoming = await session.call_tool("edit_receive", arguments)
    assert not incoming.isError
    version = incoming.structuredContent["version"]
    assert (await session.call_tool("edit_receive", arguments)).isError and reads() == 1
    compare = await session.call_tool("edit_compare", {**selection, "version": version})
    assert (
        not compare.isError and sum(isinstance(item, ImageContent) for item in compare.content) == 2
    )
    saved = await session.call_tool(
        "version_publish", {**selection, "version": version, "kind": "client"}
    )
    assert not saved.isError
    assert saved.structuredContent["status"] == "created", saved.structuredContent["status"]
    copy = saved.structuredContent["copy"]
    assert copy["source"] == source and copy["asset"] != source
    assert copy["sha256"] == hashlib.sha256(client_output).hexdigest()
    derived = copy["asset"]
    receipt = await session.call_tool("version_source", {"derived": derived})
    assert not receipt.isError
    publication = receipt.structuredContent["publication"]
    assert publication["source"] == source and publication["output_sha256"] == copy["sha256"]
    assert datetime.fromisoformat(publication["captured_at"]) == source_time
    original_and_edit = await session.call_tool("asset_lookup", {"asset_ids": [source, derived]})
    assert not original_and_edit.isError
    assert [item["id"] for item in original_and_edit.structuredContent["items"]] == [
        source,
        derived,
    ]
    print("Verified generated attachment through SunHive MCP prepare, compare, publish and lineage")
    return derived
