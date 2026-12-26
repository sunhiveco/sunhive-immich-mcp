"""OAuth discovery, browser consent and public-client protocol endpoints."""

from html import escape
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from sunhive_immich.adapters.cimd import ClientDirectory
from sunhive_immich.adapters.remote_http import (
    VerificationUnavailable,
    VerifiedAccess,
    VerifyAccess,
)
from sunhive_immich.application.oauth import READ_SCOPE, SCOPES, OAuth
from sunhive_immich.domain.oauth import CHALLENGE, Authorization, OAuthDenied, registered_redirect
from sunhive_immich.domain.photos import Unavailable

_DISCOVERY = "/.well-known/oauth-authorization-server"
_AUTHORIZE = "/oauth/authorize"
_TOKEN = "/oauth/token"
_REVOKE = "/oauth/revoke"
_PATHS = {_DISCOVERY, _AUTHORIZE, _TOKEN, _REVOKE}
_LIMIT = 8192
_RESERVED = {"code", "state", "iss", "error", "error_description"}
_SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; form-action 'self'",
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}


def _fields(raw: bytes) -> dict[str, str]:
    try:
        if len(raw) > _LIMIT:
            raise ValueError
        pairs = parse_qsl(
            raw.decode("ascii"),
            encoding="utf-8",
            errors="strict",
            keep_blank_values=True,
            max_num_fields=24,
        )
        if len(pairs) != len(dict(pairs)):
            raise ValueError
        return dict(pairs)
    except ValueError:
        raise OAuthDenied("invalid_request") from None


async def _form(request: Request) -> dict[str, str]:
    if request.headers.get("content-type", "").partition(";")[0] != (
        "application/x-www-form-urlencoded"
    ):
        raise OAuthDenied("invalid_request")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > _LIMIT:
            raise OAuthDenied("invalid_request")
        body.extend(chunk)
    return _fields(bytes(body))


def _failure(error: OAuthDenied) -> JSONResponse:
    return JSONResponse(
        {"error": error.error},
        status_code=503 if error.error == "temporarily_unavailable" else 400,
        headers=_SECURITY_HEADERS,
    )


def _callback(uri: str, fields: dict[str, str]) -> str:
    url = urlsplit(uri)
    suffix = urlencode(fields)
    query = f"{url.query}&{suffix}" if url.query else suffix
    return urlunsplit(url._replace(query=query))


def local_verifier(issuer: str, oauth: OAuth, clients: ClientDirectory) -> VerifyAccess:
    async def verify(token: str) -> VerifiedAccess | None:
        try:
            grant = await oauth.verify(token)
        except Unavailable:
            raise VerificationUnavailable from None
        if grant is None or not clients.known(grant.client_id):
            return None
        return VerifiedAccess(issuer, grant.subject, grant.client_id, oauth.resource, grant.scopes)

    return verify


def _consent_page(
    fields: dict[str, str], client: str, redirect: str, *, denied: bool = False
) -> HTMLResponse:
    hidden = "".join(
        f'<input type="hidden" name="{key}" value="{escape(fields[key], quote=True)}">'
        for key in (
            "client_id",
            "redirect_uri",
            "response_type",
            "resource",
            "code_challenge",
            "code_challenge_method",
            "state",
            "scope",
        )
        if key in fields
    )
    heading = "Sign-in failed or this client has no active account link." if denied else ""
    callback = urlsplit(redirect)
    warning = (
        "<p>Continue only if you started this request in a trusted local client.</p>"
        if (callback.scheme == "http")
        else ""
    )
    scope = escape(fields.get("scope") or "Tools permitted by your Immich account link")
    # Chromium applies form-action to the validated callback after the POST redirect.
    policy = (
        _SECURITY_HEADERS["Content-Security-Policy"] + f" {callback.scheme}://{callback.netloc}"
    )
    return HTMLResponse(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Connect to SunHive Immich</title><main><h1>Connect to SunHive Immich</h1>"
        f"<p>Client <code>{escape(client)}</code></p>"
        f"<p>Returns to <strong>{escape(callback.hostname or '')}</strong></p>{warning}"
        f"<p>Access requested <code>{scope}</code></p>"
        "<p>Approving lets this client use the requested tools within your linked account permissions.</p>"
        f'<p role="status">{heading}</p><form method="post" action="{_AUTHORIZE}">{hidden}'
        '<p><label>Username <input name="username" autocomplete="username" required></label></p>'
        '<p><label>Password <input name="password" type="password" '
        'autocomplete="current-password" required></label></p>'
        '<button name="decision" value="approve">Sign in and approve</button> '
        '<button formnovalidate name="decision" value="deny">Cancel</button></form></main></html>',
        status_code=401 if denied else 200,
        headers=_SECURITY_HEADERS | {"Content-Security-Policy": policy},
    )


def standalone_oauth_app(
    issuer: str, oauth: OAuth, clients: ClientDirectory, mcp: ASGIApp
) -> ASGIApp:
    host = urlsplit(issuer).netloc

    async def discovery(_: Request) -> Response:
        return JSONResponse(
            {
                "issuer": issuer,
                "authorization_endpoint": issuer + _AUTHORIZE,
                "token_endpoint": issuer + _TOKEN,
                "revocation_endpoint": issuer + _REVOKE,
                "response_types_supported": ["code"],
                "response_modes_supported": ["query"],
                "grant_types_supported": ["authorization_code", "refresh_token"],
                "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": ["none"],
                "revocation_endpoint_auth_methods_supported": ["none"],
                "client_id_metadata_document_supported": True,
                "authorization_response_iss_parameter_supported": True,
                "scopes_supported": sorted(SCOPES),
            },
            headers=_SECURITY_HEADERS,
        )

    async def authorize(request: Request) -> Response:
        try:
            post = request.method == "POST"
            if post and (request.headers.getlist("origin") != [issuer] or request.url.query):
                raise OAuthDenied("invalid_request")
            fields = await _form(request) if post else _fields(request.scope["query_string"])
            client, redirect, state = (
                fields.get("client_id", ""),
                fields.get("redirect_uri", ""),
                fields.get("state", ""),
            )
            if (
                not registered_redirect(redirect, await clients.redirects(client))
                or _RESERVED
                & dict(parse_qsl(urlsplit(redirect).query, keep_blank_values=True)).keys()
            ):
                raise OAuthDenied("invalid_request")
            if (
                fields.get("response_type") != "code"
                or fields.get("response_mode", "query") != "query"
                or fields.get("resource") != oauth.resource
                or fields.get("code_challenge_method") != "S256"
                or not CHALLENGE.fullmatch(fields.get("code_challenge", ""))
                or not 1 <= len(state) <= 512
                or not state.isprintable()
            ):
                raise OAuthDenied("invalid_request")
            scopes = frozenset(fields.get("scope", "").split())
            if scopes and (not scopes <= SCOPES or READ_SCOPE not in scopes):
                raise OAuthDenied("invalid_scope")
            if not post:
                return _consent_page(fields, client, redirect)
            result = {"state": state, "iss": issuer}
            if fields.get("decision") == "deny":
                result["error"] = "access_denied"
            elif fields.get("decision") == "approve":
                intent = Authorization(client, redirect, fields["code_challenge"], scopes)
                try:
                    result["code"] = await oauth.authorize(
                        intent, fields.get("username", ""), fields.get("password", "")
                    )
                except OAuthDenied as error:
                    if error.error == "access_denied":
                        return _consent_page(fields, client, redirect, denied=True)
                    raise
            else:
                raise OAuthDenied("invalid_request")
            return RedirectResponse(_callback(redirect, result), 303, headers=_SECURITY_HEADERS)
        except OAuthDenied as error:
            return _failure(error)

    def public_client(request: Request, fields: dict[str, str]) -> str:
        client = fields.get("client_id", "")
        if (
            not clients.known(client)
            or "authorization" in request.headers
            or {"client_secret", "client_assertion", "client_assertion_type"} & fields.keys()
        ):
            raise OAuthDenied("invalid_client")
        return client

    async def token(request: Request) -> Response:
        try:
            fields = await _form(request)
            client = public_client(request, fields)
            grant_type = fields.get("grant_type")
            if grant_type == "authorization_code":
                if fields.get("resource") != oauth.resource:
                    raise OAuthDenied("invalid_target")
                redirect = fields.get("redirect_uri", "")
                if not registered_redirect(redirect, await clients.redirects(client)):
                    raise OAuthDenied("invalid_grant")
                result = await oauth.issue(
                    client,
                    fields.get("code", ""),
                    redirect=redirect,
                    verifier=fields.get("code_verifier", ""),
                )
            elif grant_type == "refresh_token":
                if fields.get("resource", oauth.resource) != oauth.resource:
                    raise OAuthDenied("invalid_target")
                if "scope" in fields:
                    raise OAuthDenied("invalid_scope")
                result = await oauth.issue(client, fields.get("refresh_token", ""))
            else:
                raise OAuthDenied("unsupported_grant_type")
            return JSONResponse(
                {
                    "access_token": result.access_token,
                    "refresh_token": result.refresh_token,
                    "token_type": "Bearer",
                    "scope": " ".join(sorted(result.scopes)),
                    "expires_in": oauth.access_seconds,
                },
                headers=_SECURITY_HEADERS | {"Pragma": "no-cache"},
            )
        except OAuthDenied as error:
            return _failure(error)

    async def revoke(request: Request) -> Response:
        try:
            fields = await _form(request)
            client = public_client(request, fields)
            await oauth.revoke(client, fields.get("token", ""))
            return Response(headers=_SECURITY_HEADERS)
        except OAuthDenied as error:
            return _failure(error)

    routes = Starlette(
        routes=[
            Route(_DISCOVERY, discovery),
            Route(_AUTHORIZE, authorize, methods=["GET", "POST"]),
            Route(_TOKEN, token, methods=["POST"]),
            Route(_REVOKE, revoke, methods=["POST"]),
        ]
    )
    routes.router.redirect_slashes = False

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] not in _PATHS:
            await mcp(scope, receive, send)
            return
        request = Request(scope, receive)
        if scope["scheme"] != "https" or request.headers.getlist("host") != [host]:
            await Response(status_code=403, headers=_SECURITY_HEADERS)(scope, receive, send)
            return
        # Resolve repository errors at the route, before Starlette has sent an error response.
        await routes(scope, receive, send)

    async def unavailable(_: Request, __: Exception) -> Response:
        return _failure(OAuthDenied("temporarily_unavailable"))

    routes.add_exception_handler(Unavailable, unavailable)
    return app
