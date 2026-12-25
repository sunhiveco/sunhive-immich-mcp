"""Measure installed entry points over an actual MCP stdio connection."""

import asyncio
import base64
import io
from argparse import ArgumentParser
from pathlib import Path
from statistics import median
from time import perf_counter

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image
from runner import require_blacksmith

FLAGS = [
    "run",
    "--rm",
    "-i",
    "--network=none",
    "--read-only",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges",
    "--pids-limit=48",
    "--memory=512m",
    "sunhive-m9:ci",
]


async def main(params: StdioServerParameters):
    started = perf_counter()
    async with (
        asyncio.timeout(100),
        stdio_client(params) as streams,
        ClientSession(*streams) as client,
    ):
        await client.initialize()
        assert len((await client.list_tools()).tools) == 14
        print(f"Startup and tool list {(perf_counter() - started) * 1000:.0f} ms")
        results = {}
        for _ in range(6):
            start = perf_counter()
            page = await client.call_tool("search_photos", {"limit": 6})
            assert not page.isError and page.structuredContent["count"] == 6
            results.setdefault("search", []).append(perf_counter() - start)
            handle = page.structuredContent["sheet"]
            for tool, args, size in [
                ("asset_contact_sheet", {}, (1200, 408)),
                ("asset_preview", {"number": 2}, (960, 640)),
            ]:
                start = perf_counter()
                response = await client.call_tool(tool, {"sheet": handle, **args})
                results.setdefault(tool, []).append(perf_counter() - start)
                assert not response.isError
                part = response.content[0]
                assert part.type == "image" and part.mimeType == "image/jpeg"
                with Image.open(io.BytesIO(base64.b64decode(part.data, validate=True))) as photo:
                    photo.load()
                    assert photo.size == size and not photo.getexif()
        marker = "untrusted-synthetic-handle"
        denied = await client.call_tool("asset_preview", {"sheet": marker, "number": 1})
        assert denied.isError and marker not in str(denied)
        for name, samples in results.items():
            print(
                f"{name} median {median(samples) * 1000:.0f} ms worst {max(samples) * 1000:.0f} ms"
            )
            assert max(samples) < 10


if __name__ == "__main__":
    require_blacksmith()
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--wheel-cli", type=Path)
    args = parser.parse_args()
    params = (
        StdioServerParameters(command=str(args.wheel_cli.resolve()))
        if args.wheel_cli is not None
        else StdioServerParameters(command="docker", args=FLAGS)
    )
    asyncio.run(main(params))
