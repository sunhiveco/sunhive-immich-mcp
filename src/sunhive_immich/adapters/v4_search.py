"""Translate only supported v4 typed predicates. No arbitrary filter pass-through."""

from datetime import UTC

from sunhive_immich.domain.photos import Query, Unavailable


def request(query: Query, cursor: str | None) -> tuple[str, dict[str, object]]:
    filters: dict[str, object] = {
        "visibility": {"eq": query.visibility}
        if query.visibility != "all"
        else {"in": ["timeline", "archive", "hidden"]},
        "isOffline": {"eq": False},
    }
    for key, value in (
        ("city", query.city),
        ("state", query.state),
        ("country", query.country),
        ("make", query.make),
        ("model", query.model),
        ("lensModel", query.lens),
        ("type", query.kind),
        ("rating", query.rating),
        ("originalFileName", query.filename),
        ("description", query.description),
        ("libraryId", str(query.library) if query.library else None),
    ):
        if value is not None:
            filters[key] = {"eq": value}
    for key, ids in (
        ("personIds", query.people),
        ("albumIds", query.albums),
        ("tagIds", query.tags),
    ):
        if ids:
            filters[key] = {"all": list(map(str, ids))}
    if query.minimum_bytes is not None:
        filters["fileSizeInBytes"] = {"gte": query.minimum_bytes}
    if query.since or query.until:
        filters["createdAt" if query.date_field == "upload" else "takenAt"] = {
            k: d.astimezone(UTC).isoformat()
            for k, d in (("gte", query.since), ("lt", query.until))
            if d
        }
    if query.ocr:
        filters["ocr"] = {"matches": query.ocr}
    if query.unfiled:
        filters["hasAlbums"] = {"eq": False}
    if query.favorites:
        filters["isFavorite"] = {"eq": True}
    body: dict[str, object] = {"filter": filters, "size": query.limit, "withExif": False}
    if query.random:
        if cursor:
            raise Unavailable
        return "search/random", body
    if cursor:
        body["cursor"] = cursor
    if query.text or query.reference:
        if query.text:
            body["query"] = query.text
        else:
            body["queryAssetId"] = str(query.reference)
        return "search/smart", body
    if query.sort:
        body["orderBy"] = {
            "field": {"taken": "fileCreatedAt", "size": "fileSizeInBytes", "rating": "rating"}[
                query.sort_field
            ],
            "direction": query.sort,
        }
    return "search/metadata", body
