"""Display generated MCP results in a Tk window on the hosted runner's virtual desktop."""

import asyncio
import base64
import io
import os
import tkinter as tk

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from packaged import FLAGS
from PIL import Image, ImageChops, ImageStat, ImageTk


async def picture(client, tool, **arguments):
    result = await client.call_tool(tool, arguments)
    assert not result.isError
    with Image.open(io.BytesIO(base64.b64decode(result.content[0].data, validate=True))) as jpeg:
        return jpeg.convert("RGB")


def difference(left, right):
    return sum(ImageStat.Stat(ImageChops.difference(left, right)).mean) / 3


async def main(window):
    launch = StdioServerParameters(command="docker", args=FLAGS)
    async with (
        asyncio.timeout(45),
        stdio_client(launch) as streams,
        ClientSession(*streams) as client,
    ):
        await client.initialize()
        page = (
            await client.call_tool("search_photos", {"text": "sunset", "limit": 3})
        ).structuredContent
        assert page["count"] == 3
        sheet = page["sheet"]
        photo = await picture(client, "asset_contact_sheet", sheet=sheet)
        assert photo.size == (720, 204)
        grid = tk.Canvas(window, width=720, height=204, highlightthickness=0)
        grid.pack()
        contact = ImageTk.PhotoImage(photo)
        grid.create_image(0, 0, image=contact, anchor="nw")
        selection = []
        grid.bind("<Button-1>", lambda event: selection.append(1 + event.x // 240))
        window.update()
        assert grid.winfo_viewable()
        grid.event_generate("<Button-1>", x=360, y=83)
        window.update()
        assert selection == [2]
        enlarged = await picture(client, "asset_preview", sheet=sheet, number=selection[0])
        preview = ImageTk.PhotoImage(enlarged)
        panel = tk.Label(window, image=preview)
        panel.pack()
        window.update()
        assert panel.winfo_viewable()
        # Compare pixels read back from Tk after display, ignoring tile borders and labels.
        thumb = ImageTk.getimage(preview).convert("RGB").resize((232, 155))
        pixels = ImageTk.getimage(contact).convert("RGB")
        scores = [
            difference(thumb, pixels.crop((i * 240 + 4, 9, i * 240 + 236, 164))) for i in range(3)
        ]
        assert scores[1] < 6 and scores[1] + 5 < min(scores[0], scores[2]), scores
    async with (
        asyncio.timeout(30),
        stdio_client(launch) as streams,
        ClientSession(*streams) as fresh,
    ):
        await fresh.initialize()
        denied = await fresh.call_tool("asset_preview", {"sheet": sheet, "number": 2})
        assert denied.isError and sheet not in str(denied)
    print("Desktop image selection and restart isolation passed")


if __name__ == "__main__":
    if os.getenv("RUNNER_ENVIRONMENT") != "github-hosted":
        raise SystemExit("Disposable hosted runner required")
    root = tk.Tk()
    try:
        asyncio.run(main(root))
    finally:
        root.destroy()
