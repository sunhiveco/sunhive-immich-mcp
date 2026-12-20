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
                "search_photos",
                "get_contact_sheet",
                "get_preview",
                "get_thumbnail",
                "get_previews",
                "list_relations",
                "count_photos",
                "get_capabilities",
                "inspect_library",
            }
            assert all(t.annotations.readOnlyHint for t in tools)
            result = await client.call_tool("search_photos", {"text": "sunset", "limit": 2})
            assert not result.isError, result.content
            page = result.structuredContent
            assert page["count"] == 2 and page["more"]
            for tool, extra, size in [
                ("get_contact_sheet", {}, (480, 204)),
                ("get_thumbnail", {"number": 1}, (288, 192)),
                ("get_preview", {"number": 2}, (960, 640)),
            ]:
                answer = await client.call_tool(tool, {"sheet": page["sheet"], **extra})
                assert not answer.isError, answer.content
                part = answer.content[0]
                assert part.type == "image" and part.mimeType == "image/jpeg"
                with Image.open(io.BytesIO(base64.b64decode(part.data))) as image:
                    assert image.size == size and not image.getexif()
                    image.verify()
            batch = await client.call_tool(
                "get_previews", {"sheet": page["sheet"], "numbers": [2, 1]}
            )
            assert [part.type for part in batch.content] == ["image", "text", "image", "text"]
            assert "960" in batch.content[1].text
            for name, args, field in [
                ("get_capabilities", {}, "features"),
                ("inspect_library", {"sheet": page["sheet"]}, "by_month"),
                ("list_relations", {"category": "people", "sheet": page["sheet"]}, "matches"),
                ("count_photos", {"filters": {"ocr": "ticket"}}, "count"),
            ]:
                response = await client.call_tool(name, args)
                assert not response.isError and field in response.structuredContent
            similar = await client.call_tool(
                "search_photos", {"filters": {"reference": page["items"][0]["id"]}}
            )
            assert similar.structuredContent["count"] == 5
            denied = await client.call_tool("get_preview", {"sheet": "expired", "number": 1})
            assert denied.isError
            marker = "invalid-private-value"
            invalid = await client.call_tool("search_photos", {"filters": {"people": [marker]}})
            assert invalid.isError and marker not in str(invalid)
            unknown = await client.call_tool(marker, {})
            assert unknown.isError and marker not in str(unknown)

    asyncio.run(flow())
