import asyncio

import httpx

from sunhive_immich.adapters.demo import OWNER, Demo
from sunhive_immich.adapters.immich import Immich
from sunhive_immich.adapters.mcp_server import server
from sunhive_immich.adapters.render import Renderer
from sunhive_immich.application.browse import Browse
from sunhive_immich.domain.photos import Scope


async def run() -> None:
    async with httpx.AsyncClient(
        base_url="https://demo.invalid/api/",
        transport=httpx.MockTransport(Demo()),
        trust_env=False,
        timeout=5,
    ) as client:
        library = Immich(client)
        await library.check()
        await server(Browse(library, Renderer(), Scope(OWNER))).run_stdio_async()


def main() -> None:
    asyncio.run(run())


if __name__ == "__main__":
    main()
