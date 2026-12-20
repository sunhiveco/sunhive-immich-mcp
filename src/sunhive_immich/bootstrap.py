import argparse
import asyncio
import sys
from pathlib import Path
from uuid import UUID

import httpx

from sunhive_immich.adapters.credentials import read_private, read_secret
from sunhive_immich.adapters.demo import Demo
from sunhive_immich.adapters.http_server import run_http
from sunhive_immich.adapters.immich import Immich
from sunhive_immich.adapters.mcp_server import identity_server, server
from sunhive_immich.adapters.profile import Profile
from sunhive_immich.adapters.render import ContainerRenderer, Renderer
from sunhive_immich.adapters.restricted import https_client, restricted_client
from sunhive_immich.application.browse import Browse
from sunhive_immich.application.processing import Processor
from sunhive_immich.application.registry import Registry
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


async def pilot(config: Path, *, photos: bool = False, capabilities: bool = False) -> None:
    profile = Profile.parse(read_private(config))
    if profile.allowed_tools is not None and not capabilities:
        raise Unavailable
    policy = profile.photos if photos else None
    if photos and policy is None:
        raise Unavailable
    token = read_secret(profile.key_file)
    if profile.host is not None:
        client = https_client(profile.host, token, identity_only=not photos)
    else:
        if profile.port is None or profile.ca_file is None:
            raise Unavailable
        client = restricted_client(profile.port, profile.ca_file, token, identity_only=not photos)
    async with client:
        library = Immich(client, allow_admin=profile.allow_admin)
        if profile.allow_admin:
            print(
                "Warning: administrator accounts permitted for this profile. "
                "The key may read data outside the approved album.",
                file=sys.stderr,
            )
        if policy is None:

            async def verify() -> dict[str, object]:
                await library.check()
                owner, administrator = await library.identity()
                if owner != profile.owner:
                    raise Unavailable
                return {
                    "version_major": 4,
                    "expected_account": True,
                    "administrator": administrator,
                    "exact_permissions": True,
                    "media_access": False,
                }

            await identity_server(
                verify, lambda: library.auth_whoami(profile.owner)
            ).run_stdio_async()
            return
        if capabilities:
            scope = Browse.restricted_scope(
                profile.owner,
                policy.album,
                approved=policy.approved,
                excluded=policy.excluded_albums,
            )
            registry = Registry(library.access, profile.owner, profile.allowed_tools)
            browse = Browse(library, ContainerRenderer(policy.renderer_image), scope)
            await server(browse, registry=registry).run_stdio_async()
            return
        await library.check()
        browse = await Browse.pilot(
            library,
            ContainerRenderer(policy.renderer_image),
            profile.owner,
            policy.album,
            approved=policy.approved,
            excluded=policy.excluded_albums,
        )
        await server(browse).run_stdio_async()


async def run(http: bool = False) -> None:
    async with httpx.AsyncClient(
        base_url="https://demo.invalid/api/",
        transport=httpx.MockTransport(Demo()),
        trust_env=False,
        timeout=5,
    ) as client:
        library = Immich(client)
        await library.check()
        renderer = Renderer()
        app = server(
            Browse(library, renderer, Scope(await library.principal())),
            processor=None if http else Processor(renderer),
        )
        if http:
            await run_http(app)
        else:
            await app.run_stdio_async()


def main() -> None:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument(
        "--http", action="store_true", help="Serve synthetic data on authenticated loopback HTTP"
    )
    parser.add_argument(
        "--profile",
        choices=["pilot", "capabilities"],
        help="Use the restricted local stdio profile",
    )
    parser.add_argument("--config", type=Path, help="Absolute private pilot TOML path")
    parser.add_argument(
        "--photos", action="store_true", help="Enable explicitly approved pilot photos"
    )
    args = parser.parse_args()
    if args.profile:
        if args.http:
            parser.error("The pilot supports stdio only")
        path = args.config or Path.home() / ".config" / "sunhive-immich-mcp" / "config.toml"
        try:
            asyncio.run(
                pilot(path, photos=args.photos, capabilities=args.profile == "capabilities")
            )
        except (Unavailable, OSError, ValueError, httpx.HTTPError):
            print(
                "Pilot unavailable. Check local policy, TLS and account permissions.",
                file=sys.stderr,
            )
            raise SystemExit(1) from None
    elif args.config or args.photos:
        parser.error("Explicit --profile pilot required")
    else:
        asyncio.run(run(args.http))


if __name__ == "__main__":
    main()
