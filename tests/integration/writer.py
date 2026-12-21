"""Exercise configured writes against the ephemeral loopback service only."""

import base64
import hashlib
import io
from uuid import UUID

from mcp.shared.memory import create_connected_server_and_client_session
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
