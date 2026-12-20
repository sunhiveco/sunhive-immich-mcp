import asyncio
import base64
import io
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image


def test_stdio_round_trip():
    async def flow():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "sunhive_immich.bootstrap"],
            env={"PYTHONPATH": os.path.abspath("src")},
        )
        async with (
            asyncio.timeout(30),
            stdio_client(params) as streams,
            ClientSession(*streams) as client,
        ):
            await client.initialize()
            tools = (await client.list_tools()).tools
            assert {t.name for t in tools} == {
                "edit_preview",
                "edit_batch",
                "edit_compose",
                "version_list",
                "version_compare",
                "search_photos",
                "asset_contact_sheet",
                "asset_preview",
                "asset_thumbnail",
                "asset_previews",
                "library_relations",
                "search_count",
                "library_capabilities",
                "library_inspect",
            }
            assert all(t.annotations.readOnlyHint for t in tools)
            result = await client.call_tool("search_photos", {"text": "sunset", "limit": 2})
            assert not result.isError, result.content
            page = result.structuredContent
            assert page["count"] == 2 and page["more"]
            for tool, extra, size in [
                ("asset_contact_sheet", {}, (480, 204)),
                ("asset_thumbnail", {"number": 1}, (288, 192)),
                ("asset_preview", {"number": 2}, (960, 640)),
            ]:
                answer = await client.call_tool(tool, {"sheet": page["sheet"], **extra})
                assert not answer.isError, answer.content
                part = answer.content[0]
                assert part.type == "image" and part.mimeType == "image/jpeg"
                with Image.open(io.BytesIO(base64.b64decode(part.data))) as image:
                    assert image.size == size and not image.getexif()
                    image.verify()
            item = {"sheet": page["sheet"], "number": 2}
            draft = await client.call_tool(
                "edit_preview", {**item, "rotation": 90, "saturation": 0, "max_edge": 320}
            )
            assert not draft.isError, draft.content
            handle = draft.content[-1].text.split()[-1]
            with Image.open(io.BytesIO(base64.b64decode(draft.content[0].data))) as edited:
                assert edited.size == (213, 320)
                assert len(set(edited.convert("RGB").getpixel((10, 10)))) == 1
            child = await client.call_tool(
                "edit_preview", {**item, "parent": handle, "contrast": 80}
            )
            history = await client.call_tool("version_list", item)
            rows = history.structuredContent["versions"]
            assert [row["parent"] for row in rows] == [None, handle]
            pair = await client.call_tool(
                "version_compare", {**item, "version": rows[1]["version"], "baseline": handle}
            )
            assert len(pair.content) == 4
            assert pair.content[0].data == draft.content[0].data
            assert pair.content[2].data == child.content[0].data
            wrong = await client.call_tool(
                "version_compare", {**item, "number": 1, "version": handle}
            )
            assert wrong.isError
            batch = await client.call_tool(
                "asset_previews", {"sheet": page["sheet"], "numbers": [2, 1]}
            )
            assert [part.type for part in batch.content] == ["image", "text", "image", "text"]
            assert "960" in batch.content[1].text
            for name, args, field in [
                ("library_capabilities", {}, "features"),
                ("library_inspect", {"sheet": page["sheet"]}, "by_month"),
                ("library_relations", {"category": "people", "sheet": page["sheet"]}, "matches"),
                ("search_count", {"filters": {"ocr": "ticket"}}, "count"),
            ]:
                response = await client.call_tool(name, args)
                assert not response.isError and field in response.structuredContent
            similar = await client.call_tool(
                "search_photos", {"filters": {"reference": page["items"][0]["id"]}}
            )
            assert similar.structuredContent["count"] == 5
            denied = await client.call_tool("asset_preview", {"sheet": "expired", "number": 1})
            assert denied.isError
            marker = "invalid-private-value"
            invalid = await client.call_tool("search_photos", {"filters": {"people": [marker]}})
            assert invalid.isError and marker not in str(invalid)
            unknown = await client.call_tool(marker, {})
            assert unknown.isError and marker not in str(unknown)

    asyncio.run(flow())
