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
            assert {t.name for t in tools} == {"search_photos", "get_contact_sheet", "get_preview"}
            assert all(t.annotations.readOnlyHint for t in tools)
            result = await client.call_tool("search_photos", {"text": "sunset", "limit": 2})
            assert not result.isError, result.content
            page = result.structuredContent
            assert page["count"] == 2 and page["more"]
            for tool, extra, size in [
                ("get_contact_sheet", {}, (480, 204)),
                ("get_preview", {"number": 2}, (960, 640)),
            ]:
                answer = await client.call_tool(tool, {"sheet": page["sheet"], **extra})
                assert not answer.isError, answer.content
                part = answer.content[0]
                assert part.type == "image" and part.mimeType == "image/jpeg"
                with Image.open(io.BytesIO(base64.b64decode(part.data))) as image:
                    assert image.size == size and not image.getexif()
                    image.verify()
            denied = await client.call_tool("get_preview", {"sheet": "expired", "number": 1})
            assert denied.isError

    asyncio.run(flow())
