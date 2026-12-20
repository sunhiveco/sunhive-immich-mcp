import httpx
import pytest

from sunhive_immich.adapters.restricted import _allowed

ORIGIN = httpx.URL("https://127.0.0.1:18443/")
PHOTO = "de11eab1-cc36-4650-b453-66e2b102b136"


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:18443/api/users/me",
        "https://example.invalid/api/users/me",
        "https://127.0.0.1:18444/api/users/me",
        "https://user@127.0.0.1:18443/api/users/me",
        "/api/users/me?extra=x",
        "/api/shared-links",
        f"/api/assets/{PHOTO}/original",
        f"/api/assets/{PHOTO}/thumbnail?size=original",
        f"/api/assets/{PHOTO}/thumbnail?size=preview&size=original",
        "/api/%75sers/me",
        "/api/admin/users",
        "/api/search/smart",
    ],
)
def test_untrusted_endpoint_or_route(url):
    assert not _allowed(httpx.Request("GET", ORIGIN.join(url)), ORIGIN)


def test_only_exact_routes_and_methods():
    path = ORIGIN.join(f"api/assets/{PHOTO}/thumbnail?size=preview")
    assert _allowed(httpx.Request("GET", path), ORIGIN)
    assert _allowed(httpx.Request("POST", ORIGIN.join("api/search/metadata")), ORIGIN)
    for method in ("PUT", "PATCH", "DELETE", "POST"):
        assert not _allowed(httpx.Request(method, path), ORIGIN)
    for header in ("host", "cookie", "authorization", "x-api-key"):
        assert not _allowed(httpx.Request("GET", path, headers={header: "unexpected"}), ORIGIN)
    assert not _allowed(
        httpx.Request("GET", path, extensions={"sni_hostname": "untrusted"}), ORIGIN
    )
