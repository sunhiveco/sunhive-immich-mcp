import asyncio
from uuid import UUID, uuid4

import httpx
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from sunhive_immich.adapters.archive import LocalArchive
from sunhive_immich.adapters.demo import OWNER, Demo
from sunhive_immich.adapters.immich import Immich
from sunhive_immich.adapters.render import Renderer
from sunhive_immich.application.archive import ArchiveChange
from sunhive_immich.application.browse import Browse
from sunhive_immich.application.transfers import Transfers
from sunhive_immich.bootstrap import workbench_server
from sunhive_immich.domain.archive import Rendition, digest
from sunhive_immich.domain.operations import Actor, Refused
from sunhive_immich.domain.photos import Scope, Unavailable


def test_archive_recovery_approval_and_isolation(tmp_path):
    async def flow():
        root = uuid4()
        actor = Actor(OWNER, uuid4())
        original = digest(b"fixture")
        rows = tuple(Rendition(root, original, b"demo" * i, ("{}",) * i) for i in (1, 2))

        async def recheck():
            return original

        class Reviewer:
            async def confirm(self, plan):
                return allowed

        allowed = False
        store = LocalArchive(tmp_path)
        change = ArchiveChange(store, actor, root, recheck, rows)
        with pytest.raises(Refused):
            await change.commit(Reviewer())
        assert not store.history(root).entries
        allowed = True
        before = await change.commit(Reviewer())
        assert before.entries[1].parent == before.entries[0].id
        assert (await change.commit(Reviewer())).entries == before.entries
        with pytest.raises(Refused):
            store.apply(root, 0, before.entries[1].id, ())
        with pytest.raises(Unavailable):
            store.image(uuid4(), before.entries[0].id)
        saved = before.entries[1].id
        await ArchiveChange(store, actor, root, recheck, primary=saved).commit(Reviewer())
        store.close()
        again = LocalArchive(tmp_path)
        assert again.history(root).primary == saved
        assert again.image(root, saved) == rows[1].content
        original = digest(b"changed")
        with pytest.raises(Refused):
            await ArchiveChange(again, actor, root, recheck, primary=root).commit(Reviewer())
        again.close()

    asyncio.run(flow())


def test_resume_replay_and_expiry():
    now = 0
    stages = Transfers(lambda: now)
    key = stages.begin(3, digest(b"abc"))
    assert stages.append(key, 0, b"ab") == stages.append(key, 0, b"ab")
    with pytest.raises(Unavailable):
        stages.append(key, 1, b"x")
    with pytest.raises(Unavailable):
        stages.finish(key)
    assert stages.begin(3, digest(b"abc")) == key
    stages.append(key, 2, b"c")
    assert stages.finish(key) == b"abc"
    with pytest.raises(Unavailable):
        stages.finish(key)
    key = stages.begin(2, digest(b"ab"))
    stages.append(key, 0, b"ba")
    with pytest.raises(Unavailable):
        stages.finish(key)
    key = stages.begin(2, digest(b"ab"))
    now = 301
    with pytest.raises(Unavailable):
        stages.status(key)


def test_integrated_workbench(monkeypatch):
    async def approve(self, plan):
        return True

    monkeypatch.setattr("sunhive_immich.bootstrap.TerminalReviewer.confirm", approve)

    async def flow():
        demo = Demo()
        archive = LocalArchive()
        renderer = Renderer()
        async with httpx.AsyncClient(
            base_url="https://demo.invalid/api/", transport=httpx.MockTransport(demo)
        ) as client:
            app = workbench_server(
                demo, Browse(Immich(client), renderer, Scope(OWNER)), renderer, archive
            )
            async with create_connected_server_and_client_session(app) as session:

                async def call(tool, **args):
                    result = await session.call_tool(tool, args)
                    assert not result.isError, (tool, result.content)
                    return result

                page = (await call("search_photos", limit=2)).structuredContent
                item = dict(sheet=page["sheet"], number=1)
                await call("asset_details", **item)
                assert (await call("processing_health")).structuredContent["ready"]
                gallery = await call("transfer_gallery", sheet=page["sheet"], numbers=[1, 2])
                assert gallery.structuredContent["data"].startswith("UEs")
                assert (
                    await session.call_tool(
                        "transfer_gallery", {"sheet": page["sheet"], "numbers": [1, 1]}
                    )
                ).isError
                await call("curation_highlights", sheet=page["sheet"])
                await call("edit_compose", sheet=page["sheet"], numbers=[1, 2])
                await call("edit_batch", sheet=page["sheet"], numbers=[1, 2], preset="warm")
                draft = await call("edit_preview", **item, preset="monochrome", warmth=5)
                saved = (
                    await call("version_save", **item, version=draft.content[-1].text.split()[-1])
                ).structuredContent
                selected = saved["versions"][0]["id"]
                assert UUID(selected) != UUID(saved["source"])
                await call("version_set_primary", **item, primary=selected)
                view = await call("version_view", **item)
                assert view.content[0].data != view.content[1].data
                chunk = (
                    await call("transfer_download", **item, version=selected)
                ).structuredContent
                key = (
                    await call("transfer_begin", size=chunk["size"], sha256=chunk["sha256"])
                ).structuredContent["handle"]
                await call("transfer_chunk", handle=key, offset=0, data=chunk["data"])
                result = await call("transfer_finish", **item, version=selected, handle=key)
                assert result.structuredContent["duplicate"]
                assert (await session.call_tool("transfer_cancel", {"handle": key})).isError
                preview = await call(
                    "operation_preview",
                    action="favorite",
                    asset_ids=[saved["source"]],
                    value="false",
                )
                await call("operation_execute", plan_id=preview.structuredContent["plan_id"])
                assert not (await call("asset_details", **item)).structuredContent["favorite"]
        archive.close()

    asyncio.run(flow())
