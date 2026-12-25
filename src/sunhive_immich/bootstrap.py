import argparse
import asyncio
import sys
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.types import ASGIApp

from sunhive_immich.adapters.archive import LocalArchive
from sunhive_immich.adapters.catalog_tools import register_catalog
from sunhive_immich.adapters.client_edit_tools import register_client_edits
from sunhive_immich.adapters.credentials import read_private, read_secret
from sunhive_immich.adapters.curation import register_curation
from sunhive_immich.adapters.database.sqlite.link_receipts import LinkReceipts
from sunhive_immich.adapters.database.sqlite.staging import UploadJournal
from sunhive_immich.adapters.database.sqlite.version_lineage import VersionLineage
from sunhive_immich.adapters.demo import Demo
from sunhive_immich.adapters.export_store import PrivateExports
from sunhive_immich.adapters.http_server import run_http
from sunhive_immich.adapters.immich import PILOT, Immich
from sunhive_immich.adapters.insights_tools import register_insights
from sunhive_immich.adapters.mcp_server import Bounded, identity_server, server
from sunhive_immich.adapters.organization import (
    TerminalReviewer,
    register_operations,
    register_organization,
)
from sunhive_immich.adapters.organization_store import GeneratedStore
from sunhive_immich.adapters.profile import PrefixProfile, Profile, WriterProfile
from sunhive_immich.adapters.remote_http import (
    Introspection,
    ProtectedResource,
    VerificationUnavailable,
    linked_browse_app,
    recheck_request_access,
)
from sunhive_immich.adapters.remote_profile import RemoteSettings
from sunhive_immich.adapters.render import ContainerRenderer, Renderer
from sunhive_immich.adapters.report_tools import register_reports
from sunhive_immich.adapters.restricted import https_client, restricted_client, validate_host
from sunhive_immich.adapters.transfer_tools import register_transfers
from sunhive_immich.adapters.url_import import HostAttachments, HttpsImport
from sunhive_immich.adapters.v4.api import Api
from sunhive_immich.adapters.v4.collections import Collections
from sunhive_immich.adapters.v4.metadata import Metadata
from sunhive_immich.adapters.v4.reports import AccountReports
from sunhive_immich.adapters.v4.transfers import V4Transfers
from sunhive_immich.adapters.workbench import register_workbench
from sunhive_immich.application.browse import Browse
from sunhive_immich.application.client_gallery import ClientGallery
from sunhive_immich.application.operations import Operations
from sunhive_immich.application.organization import Organization
from sunhive_immich.application.processing import Processor
from sunhive_immich.application.registry import NAMES, Registry
from sunhive_immich.application.remote_transfers import RemoteTransfers
from sunhive_immich.application.reports import LibraryReports
from sunhive_immich.application.transfers import Transfers
from sunhive_immich.application.versions import Versions
from sunhive_immich.application.workbench import Workbench
from sunhive_immich.application.writes import Writer
from sunhive_immich.domain.client_edits import ClientEditSource
from sunhive_immich.domain.operations import Actor, Refused
from sunhive_immich.domain.photos import Scope, Unavailable
from sunhive_immich.ports.operations import Reviewer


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
        raw = read_private(path)
        try:
            profile = Profile.parse(raw)
        except Unavailable:
            try:
                profile = WriterProfile.parse(raw)
            except Unavailable:
                profile = PrefixProfile.parse(raw)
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
                "writer": isinstance(profile, WriterProfile),
            }
        )
    return reports


def profile_client(profile: Profile, *, photos: bool) -> httpx.AsyncClient:
    token = read_secret(profile.key_file)
    options = {"identity_only": not photos}
    if isinstance(profile, WriterProfile):
        options["writer"] = True
    if profile.host is not None:
        return https_client(profile.host, token, **options)
    if profile.port is None or profile.ca_file is None:
        raise Unavailable
    return restricted_client(profile.port, profile.ca_file, token, **options)


async def remote_server(config: Path) -> None:
    """Explicit TLS listener for linked browse or terminal-reviewed edit profiles."""
    settings = RemoteSettings.parse(read_private(config))
    if any(principal.writer for principal in settings.principals) and not sys.stdin.isatty():
        raise Unavailable
    edit_scopes = frozenset({"photo.edit", "photo.publish"})
    resource = ProtectedResource(
        settings.resource,
        settings.issuer,
        "photo.read",
        settings.allowed_origins,
        edit_scopes if any(principal.writer for principal in settings.principals) else frozenset(),
    )
    read_private(settings.tls_key_file)
    profiles = [
        (WriterProfile if principal.writer else Profile).parse(read_private(principal.profile))
        for principal in settings.principals
    ]
    if len({profile.key_file for profile in profiles}) != len(profiles) or len(
        {(p.host, p.port, p.owner) for p in profiles}
    ) != len(profiles):
        raise Unavailable

    async with AsyncExitStack() as stack:
        identity_client = await stack.enter_async_context(
            httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=5)
        )
        verifier = Introspection(
            identity_client,
            settings.introspection_endpoint,
            resource,
            settings.introspection_client_id,
            read_secret(settings.introspection_secret_file),
        )
        apps: dict[tuple[str, str], ASGIApp] = {}
        required_scopes: dict[tuple[str, str], frozenset[str]] = {}

        async def authorize_remote_request() -> None:
            try:
                await recheck_request_access()
            except VerificationUnavailable:
                raise Unavailable from None

        for principal, profile in zip(settings.principals, profiles, strict=True):
            client = await stack.enter_async_context(profile_client(profile, photos=True))
            key = (principal.subject, principal.client_id)
            if isinstance(profile, WriterProfile):
                app = await writer_server(
                    client,
                    profile,
                    TerminalReviewer(),
                    edit_only=True,
                    authorize_request=authorize_remote_request,
                )
                required_scopes[key] = edit_scopes
            else:
                policy = profile.photos
                if policy is None or profile.allow_admin or profile.allowed_tools is not None:
                    raise Unavailable
                library = Immich(client)
                await library.check()
                browse = await Browse.pilot(
                    library,
                    ContainerRenderer(policy.renderer_image),
                    profile.owner,
                    policy.album,
                    approved=policy.approved,
                    excluded=policy.excluded_albums,
                )
                app = server(browse)
            app.settings.json_response = True
            app.settings.max_request_body_size = 65_536
            if not app.settings.stateless_http:
                app.settings.session_idle_timeout = 300
                app.settings.max_sessions = 8
            app.settings.transport_security = TransportSecuritySettings(
                allowed_hosts=[urlsplit(resource.resource).netloc],
                allowed_origins=list(resource.allowed_origins),
            )
            apps[key] = app.streamable_http_app()
            await stack.enter_async_context(app.session_manager.run())
        guarded = linked_browse_app(resource, verifier, apps, required_scopes=required_scopes)
        listener = uvicorn.Config(
            guarded,
            host="127.0.0.1",
            port=settings.port,
            ssl_certfile=str(settings.tls_cert_file),
            ssl_keyfile=str(settings.tls_key_file),
            ws="none",
            proxy_headers=False,
            access_log=False,
            log_level="warning",
            limit_concurrency=16,
            timeout_graceful_shutdown=5,
        )
        await uvicorn.Server(listener).serve()


async def writer_server(
    client: httpx.AsyncClient,
    profile: WriterProfile,
    reviewer: Reviewer,
    *,
    attachment: Callable[[Actor, str, str], Awaitable[bytes]] | None = None,
    edit_only: bool = False,
    authorize_request: Callable[[], Awaitable[None]] | None = None,
) -> FastMCP:
    """Explicit account-wide profile with an out-of-band reviewer."""
    policy = profile.writer
    if not policy.owned_library or profile.photos is not None or profile.allowed_tools is not None:
        raise Unavailable
    library = Immich(client, allow_admin=profile.allow_admin)
    expected = await library.access()
    api = Api(client, profile.owner, library.access, expected, allow_admin=profile.allow_admin)
    if not PILOT <= api.scopes:
        raise Unavailable
    if api.admin:
        print(
            "Administrator account enabled. Writes still require individual key grants and approval.",
            file=sys.stderr,
        )
    actor = Actor(profile.owner, uuid4())
    renderer = ContainerRenderer(policy.renderer_image)
    processor = Processor(renderer)
    receipts = LinkReceipts(policy.link_receipts, api.owner) if policy.link_receipts else None
    collections = Collections(
        api, receipts=receipts, hidden_people=policy.hidden_people, share_prefix=policy.share_prefix
    )
    writer = Writer(
        actor,
        (Metadata(api), collections),
        policy.actions,
        api.require,
        batch_limit=policy.batch_limit,
        report_previous=policy.private_metadata,
    )
    operations = Operations(actor, writer, reviewer)
    transfers = V4Transfers(api, authorize_mutation=authorize_request)
    exports = PrivateExports(policy.directory) if policy.directory is not None else None
    can_upload = (
        policy.uploads
        and {"asset.upload", "asset.download"} <= api.scopes
        and (not policy.album or "albumAsset.create" in api.scopes)
    )
    if attachment is None and policy.attachment_host and policy.attachment_path_prefix:
        attachment = HostAttachments(policy.attachment_host, policy.attachment_path_prefix)
    if edit_only and (
        attachment is None
        or not can_upload
        or exports is None
        or policy.archive_search
        or policy.hidden_search
        or policy.full_folders
    ):
        raise Unavailable
    lineage = (
        VersionLineage(policy.directory, actor.owner, profile.host or f"loopback:{profile.port}")
        if attachment is not None and can_upload and policy.directory is not None
        else None
    )
    journal = (
        UploadJournal(policy.directory, actor.owner)
        if policy.durable_staging and policy.directory
        else None
    )
    staging = Transfers(journal=journal, originals=policy.originals)
    visibility = {"timeline"}
    if policy.archive_search:
        visibility.add("archive")
    if policy.hidden_search:
        visibility.add("hidden")
    browse = Browse(
        library,
        renderer,
        Scope(actor.owner, visibility=frozenset(visibility), full_folders=policy.full_folders),
    )

    async def verify() -> None:
        if authorize_request is not None:
            await authorize_request()
        await api.require(PILOT)

    async def client_source(owner: Actor, source: UUID) -> ClientEditSource:
        if owner != actor:
            raise Unavailable
        revision = await transfers.check_download(actor.owner, source)
        captured_at = await transfers.capture_time(actor.owner, source)
        if authorize_request is not None:
            await authorize_request()
        return ClientEditSource(source, revision, captured_at)

    def bind(
        app: FastMCP,
        current: Callable[[], Browse],
        bounded: Bounded,
        read: ToolAnnotations,
        drafts: Callable[[], Versions],
    ) -> None:
        register_curation(app, current, bounded, read)
        register_catalog(app, collections)
        register_insights(app, current, bounded, read)
        register_reports(
            app,
            LibraryReports(current, AccountReports(api), collections),
            read,
            api.scopes,
            private_metadata=policy.private_metadata,
            face_thumbnails=policy.face_thumbnails,
            sharing="share_create" in writer.available(api.scopes),
        )
        register_operations(app, operations, writer=writer, scopes=api.scopes)
        if exports is not None:
            gallery = None
            if lineage is not None and attachment is not None:
                gallery = ClientGallery(actor, current, reviewer, source=client_source)
                register_client_edits(app, gallery, attachment)
            service = RemoteTransfers(
                actor,
                reviewer,
                transfers,
                exports,
                current,
                drafts,
                processor,
                staging,
                policy.album,
                url_import=HttpsImport(policy.import_hosts) if policy.import_hosts else None,
                lineage=lineage,
            )
            register_transfers(
                app,
                service,
                uploads=can_upload,
                downloads=policy.downloads and "asset.download" in api.scopes,
                galleries=policy.downloads,
                originals=policy.originals,
                gallery=gallery,
            )

    allowed = frozenset(
        {
            "search_photos",
            "asset_lookup",
            "asset_preview",
            "asset_previews",
            "asset_contact_sheet",
            "edit_prepare",
            "edit_receive",
            "edit_compare",
            "version_publish",
            "version_source",
        }
    )
    return server(
        browse,
        processor=processor,
        extensions=bind,
        writer_check=verify,
        writer_tools=allowed if edit_only else None,
        principal_bound=edit_only,
    )


async def writer_stdio(config: Path) -> None:
    profile = WriterProfile.parse(read_private(config))
    async with profile_client(profile, photos=True) as client:
        app = await writer_server(client, profile, TerminalReviewer())
        await app.run_stdio_async()


async def prefix_stdio(config: Path) -> None:
    profile = PrefixProfile.parse(read_private(config))
    async with profile_client(profile, photos=True) as client:
        library = Immich(client, allow_admin=profile.allow_admin)
        registry = Registry(library.access, profile.owner, profile.allowed_tools)
        scope = Scope(
            profile.owner, prefixes=profile.prefixes, include_unfiled=profile.include_unfiled
        )
        browse = Browse(library, ContainerRenderer(profile.renderer_image), scope)
        await server(browse, registry=registry).run_stdio_async()


async def pilot(config: Path, *, photos: bool = False, capabilities: bool = False) -> None:
    profile = Profile.parse(read_private(config))
    if profile.allowed_tools is not None and not capabilities:
        raise Unavailable
    policy = profile.photos if photos else None
    if photos and policy is None:
        raise Unavailable
    client = profile_client(profile, photos=photos)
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
        choices=["pilot", "capabilities", "writer", "prefixes"],
        help="Use the restricted local stdio profile",
    )
    parser.add_argument("--config", type=Path, help="Absolute private pilot TOML path")
    parser.add_argument(
        "--remote", action="store_true", help="Serve explicitly linked OAuth profiles over TLS"
    )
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
            or args.remote
        ):
            parser.error("Offline profile checks cannot start a server")
        try:
            print(json.dumps(offline_profiles(args.check_profiles)))
        except Unavailable:
            parser.error(
                "Invalid, repeated or inaccessible profile. Check owner-only files and separate destinations and keys."
            )
        return
    if args.remote:
        if (
            args.http
            or args.profile
            or args.photos
            or args.workbench
            or args.archive_dir
            or not args.config
        ):
            parser.error("--remote requires its own explicit --config")
        try:
            asyncio.run(remote_server(args.config))
        except (Unavailable, Refused, OSError, ValueError, httpx.HTTPError):
            print(
                "Remote profile unavailable. Check OAuth, TLS and linked read-only profiles.",
                file=sys.stderr,
            )
            raise SystemExit(1) from None
        return
    if args.workbench and (args.http or args.profile or args.config or args.photos):
        parser.error("The workbench accepts generated stdio data only")
    if args.archive_dir and not args.workbench:
        parser.error("An archive requires --workbench")
    if args.profile:
        if args.http:
            parser.error("Immich profiles support stdio only")
        path = args.config or Path.home() / ".config" / "sunhive-immich-mcp" / "config.toml"
        try:
            if args.profile in {"writer", "prefixes"}:
                if not args.photos or args.config is None:
                    parser.error("This profile requires --photos and an explicit --config")
                asyncio.run(writer_stdio(path) if args.profile == "writer" else prefix_stdio(path))
                return
            asyncio.run(
                pilot(path, photos=args.photos, capabilities=args.profile == "capabilities")
            )
        except (Unavailable, Refused, OSError, ValueError, httpx.HTTPError):
            print(
                "Profile unavailable. Check local policy, TLS and account permissions.",
                file=sys.stderr,
            )
            raise SystemExit(1) from None
    elif args.config or args.photos:
        parser.error("Explicit --profile required")
    else:
        asyncio.run(run(args.http, workbench=args.workbench, archive_dir=args.archive_dir))


if __name__ == "__main__":
    main()
