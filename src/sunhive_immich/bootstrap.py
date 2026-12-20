import argparse
import asyncio
from pathlib import Path
from uuid import UUID

import httpx

from sunhive_immich.adapters.credentials import read_secret
from sunhive_immich.adapters.demo import Demo
from sunhive_immich.adapters.http_server import run_http
from sunhive_immich.adapters.immich import Immich
from sunhive_immich.adapters.mcp_server import server
from sunhive_immich.adapters.render import Renderer
from sunhive_immich.adapters.restricted import restricted_client
from sunhive_immich.application.browse import Browse
from sunhive_immich.domain.photos import Scope, Unavailable


async def verify_pilot_identity(
    *, port: int, ca_file: Path, key_file: Path, expected_owner: UUID
) -> None:
    """Explicit preflight only. No media routes, client session, or implicit config."""
    if not isinstance(expected_owner, UUID) or not expected_owner.int:
        raise Unavailable
    async with restricted_client(port, ca_file, read_secret(key_file)) as client:
        library = Immich(client)
        await library.check()
        if await library.principal() != expected_owner:
            raise Unavailable


async def run(http: bool = False) -> None:
    async with httpx.AsyncClient(
        base_url="https://demo.invalid/api/",
        transport=httpx.MockTransport(Demo()),
        trust_env=False,
        timeout=5,
    ) as client:
        library = Immich(client)
        await library.check()
        app = server(Browse(library, Renderer(), Scope(await library.principal())))
        if http:
            await run_http(app)
        else:
            await app.run_stdio_async()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--http", action="store_true", help="Serve synthetic data on authenticated loopback HTTP"
    )
    asyncio.run(run(parser.parse_args().http))


if __name__ == "__main__":
    main()
