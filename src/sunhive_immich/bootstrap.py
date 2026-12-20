import argparse
import asyncio
import sys
from collections.abc import Callable
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from sunhive_immich.adapters.archive import LocalArchive
from sunhive_immich.adapters.credentials import read_private, read_secret
from sunhive_immich.adapters.curation import register_curation
from sunhive_immich.adapters.demo import Demo
from sunhive_immich.adapters.http_server import run_http
from sunhive_immich.adapters.immich import Immich
from sunhive_immich.adapters.mcp_server import Bounded, identity_server, server
from sunhive_immich.adapters.organization import TerminalReviewer, register_organization
from sunhive_immich.adapters.organization_store import GeneratedStore
from sunhive_immich.adapters.profile import Profile
from sunhive_immich.adapters.render import ContainerRenderer, Renderer
from sunhive_immich.adapters.restricted import https_client, restricted_client, validate_host
from sunhive_immich.adapters.workbench import register_workbench
from sunhive_immich.application.browse import Browse
from sunhive_immich.application.operations import Operations
from sunhive_immich.application.organization import Organization
from sunhive_immich.application.processing import Processor
from sunhive_immich.application.registry import NAMES, Registry
from sunhive_immich.application.transfers import Transfers
from sunhive_immich.application.versions import Versions
from sunhive_immich.application.workbench import Workbench
from sunhive_immich.domain.operations import Actor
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


def offline_profiles(paths: list[Path]) -> list[dict[str, object]]:
    """Review separately launched server profiles without opening a credential or a connection."""
    if not 1 <= len(paths) <= 16:
        raise Unavailable
    reports: list[dict[str, object]] = []
    destinations: set[tuple[str | None, int | None, UUID]] = set()
    keys: set[Path] = set()
    for index, path in enumerate(paths, 1):
        profile = Profile.parse(read_private(path))
        destination = (profile.host, profile.port, profile.owner)
        if destination in destinations or profile.key_file in keys:
            raise Unavailable
        destinations.add(destination)
        keys.add(profile.key_file)
        if profile.host is not None:
            validate_host(profile.host)
        elif (
            not profile.port
            or not 1024 <= profile.port <= 65535
            or not profile.ca_file
            or not profile.ca_file.is_absolute()
        ):
            raise Unavailable
        if profile.allowed_tools is not None and not profile.allowed_tools <= NAMES:
            raise Unavailable
        policy = profile.photos
        if policy:
            Browse.restricted_scope(
                profile.owner,
                policy.album,
                approved=policy.approved,
                excluded=policy.excluded_albums,
            )
        reports.append(
            {
                "profile": index,
                "transport": "https" if profile.host else "tunnel",
                "allow_admin": profile.allow_admin,
                "reviewed_assets": len(policy.approved) if policy else 0,
                "requires_capability_mode": profile.allowed_tools is not None,
                "online_verified": False,
            }
        )
    return reports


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


def workbench_server(
    demo: Demo, browse: Browse, renderer: Renderer, archive: LocalArchive
) -> FastMCP:
    reviewer = TerminalReviewer()
    actor = Actor(browse.scope.owner, uuid4())
    transfers = Transfers()

    store = GeneratedStore(demo.rows, actor)
    organization = Organization(store)
    operations = Operations(actor, store, reviewer)

    def bind(
        app: FastMCP,
        current: Callable[[], Browse],
        bounded: Bounded,
        read: ToolAnnotations,
        drafts: Callable[[], Versions],
    ) -> None:
        register_curation(app, current, bounded, read)
        register_organization(app, organization, operations, store.view)
        register_workbench(
            app, read, Workbench(current, drafts, archive, reviewer, actor, transfers, bounded)
        )

    return server(browse, processor=Processor(renderer), extensions=bind)


async def run(
    http: bool = False, *, workbench: bool = False, archive_dir: Path | None = None
) -> None:
    if (http and workbench) or (archive_dir and not workbench):
        raise Unavailable
    demo = Demo()
    async with httpx.AsyncClient(
        base_url="https://demo.invalid/api/",
        transport=httpx.MockTransport(demo),
        trust_env=False,
        timeout=5,
    ) as client:
        library = Immich(client)
        await library.check()
        renderer = Renderer()
        browse = Browse(library, renderer, Scope(await library.principal()))
        if workbench:
            archive = LocalArchive(archive_dir)
            try:
                await workbench_server(demo, browse, renderer, archive).run_stdio_async()
            finally:
                archive.close()
            return
        app = server(
            browse,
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
    parser.add_argument(
        "--workbench",
        action="store_true",
        help="Generated stdio experiments with local terminal review",
    )
    parser.add_argument(
        "--archive-dir", type=Path, help="Existing private directory for saved demo versions only"
    )
    parser.add_argument(
        "--check-profiles",
        nargs="+",
        type=Path,
        help="Offline review of separate private profile files. Does not start MCP.",
    )
    args = parser.parse_args()
    if args.check_profiles:
        import json

        if (
            args.workbench
            or args.http
            or args.profile
            or args.config
            or args.photos
            or args.archive_dir
        ):
            parser.error("Offline profile checks cannot start a server")
        try:
            print(json.dumps(offline_profiles(args.check_profiles)))
        except Unavailable:
            parser.error(
                "Invalid, repeated or inaccessible profile. Check owner-only files and separate destinations and keys."
            )
        return
    if args.workbench and (args.http or args.profile or args.config or args.photos):
        parser.error("The workbench accepts generated stdio data only")
    if args.archive_dir and not args.workbench:
        parser.error("An archive requires --workbench")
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
        asyncio.run(run(args.http, workbench=args.workbench, archive_dir=args.archive_dir))


if __name__ == "__main__":
    main()
