"""Exercise synthetic API contracts without making network calls."""

import httpx

from sunhive_immich.adapters.demo import OWNER, Demo


def test_discovery():
    with httpx.Client(
        base_url="https://demo.invalid/api/", transport=httpx.MockTransport(Demo())
    ) as client:
        assert client.get("server/features").json()["smartSearch"]
        assert client.get("users/me").json()["id"] == str(OWNER)
        assert set(client.get("api-keys/me").json()["permissions"]) == {
            "asset.read",
            "asset.view",
            "user.read",
            "album.read",
        }
        assert client.get("albums", params={"assetId": "missing"}).json() == []
        assert client.get("assets/invalid/original").status_code == 404
        assert client.post("albums", json={}).status_code == 404


def test_structured_search_and_similarity():
    api = Demo()
    with httpx.Client(
        base_url="https://demo.invalid/api/", transport=httpx.MockTransport(api)
    ) as client:

        def search(filters, **extra):
            data = client.post("search/metadata", json={"filter": filters, **extra}).json()
            return [item["id"] for item in data["assets"]["items"]]

        ids = [row["id"] for row in api.rows]
        both = [person["id"] for person in api.rows[0]["people"]]
        tags = [tag["id"] for tag in api.rows[0]["tags"]]
        assert search({"personIds": {"all": both}, "tagIds": {"all": tags}}) == [ids[0], ids[6]]
        assert search({"ocr": {"matches": "TICKET"}, "hasAlbums": {"eq": False}}) == [ids[0]]
        assert search({"id": {"eq": ids[0]}, "originalFileName": {"eq": "scene-01.jpg"}}) == [
            ids[0]
        ]
        assert search(
            {
                "city": {"eq": "Amber Bay"},
                "takenAt": {"gte": "2026-01-01T12:00:00Z", "lt": "2026-01-05T12:00:00Z"},
            },
            orderBy={"field": "fileCreatedAt", "direction": "desc"},
        ) == [ids[2], ids[0]]
        albums = client.get("albums", params={"assetId": ids[8]}).json()
        assert len(albums) == 2
        assert search({"albumIds": {"all": [a["id"] for a in albums]}}) == [ids[8]]
        similar = client.post("search/smart", json={"queryAssetId": ids[0]}).json()
        assert [a["id"] for a in similar["assets"]["items"]] == [ids[i] for i in (2, 4, 6, 8, 9)]
        assert client.post("search/smart", json={"queryAssetId": "absent"}).status_code == 404
        assert client.post("search/metadata", json={"filter": {"unknown": {}}}).status_code == 400
        samples = client.post("search/random", json={"size": 2}).json()
        assert len(samples) == 2 and samples[0]["id"] != samples[1]["id"]
