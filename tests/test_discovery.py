from dataclasses import replace
from datetime import date, datetime
from uuid import UUID

import pytest

from sunhive_immich.application.discovery import catalog, summarize
from sunhive_immich.domain.photos import Asset, Label, Unavailable


def photo(i: int) -> Asset:
    return Asset(
        id=UUID(int=i),
        owner=UUID(int=90),
        taken=datetime.fromisoformat("2024-02-29T23:00:00-05:00"),
        kind="IMAGE",
        visibility="timeline",
        archived=False,
        trashed=False,
        offline=False,
        favorite=True,
    )


@pytest.mark.parametrize("category", ["people", "albums", "tags"])
def test_catalog_distinguishes_names_and_deduplicates_members(category):
    one = Label(id=UUID(int=20), name="Park")
    two = Label(id=UUID(int=21), name="Park")
    first = replace(photo(1), **{category: (one, one, two)})
    second = replace(photo(2), **{category: (two,)})
    rows = catalog([first, first, second], category, " PAR ")
    assert [row["count"] for row in rows] == [1, 2]
    assert catalog([first, second], category, str(two.id)) == rows[1:]
    assert rows[0]["asset_ids"] == [str(first.id)]
    assert rows[1]["earliest"] == "2024-02-29"
    assert catalog([first, second], category, "missing") == []


def test_stack_hints_require_visible_peers():
    group = UUID(int=77)
    raw = replace(photo(1), stack=group, extension=".dng")
    jpeg = replace(photo(2), stack=group, extension=".jpg")
    third = replace(photo(3), stack=group, extension=".jpg")
    assert summarize([raw])["raw_jpeg_candidates"] == []
    assert summarize([jpeg, raw])["raw_jpeg_candidates"] == [[str(raw.id), str(jpeg.id)]]
    assert summarize([raw, jpeg, third])["burst_candidates"] == [
        [str(a.id) for a in (raw, jpeg, third)]
    ]
    assert (
        summarize([raw, jpeg, replace(third, taken=third.taken.replace(minute=30))])[
            "burst_candidates"
        ]
        == []
    )


def test_unknown_categories_are_denied_even_for_empty_selections():
    with pytest.raises(Unavailable):
        catalog([], "owner")


def test_summary_does_not_disclose_references_outside_the_selection():
    missing = UUID(int=55)
    item = replace(photo(1), live_photo=missing, stack=missing, duplicate=missing)
    result = summarize([item])
    assert result["live_photos"] == result["stacks"] == result["duplicate_groups"] == []
    assert str(missing) not in str(result)
    assert summarize([])["busiest_days"] == []


def test_scoped_groups_storage_and_activity_use_unique_assets():
    group = UUID(int=88)
    video = replace(photo(2), kind="VIDEO", size=None)
    first = replace(
        photo(1),
        live_photo=video.id,
        size=120,
        duplicate=group,
        stack=group,
        city="Test City",
        country="Test Country",
    )
    second = replace(
        photo(3),
        taken=datetime.fromisoformat("2028-02-29T04:00:00+00:00"),
        size=100,
        duplicate=group,
        stack=group,
    )
    result = summarize([first, video, first, second], date(2028, 2, 29))
    assert result["count"] == 3
    assert result["by_month"] == {"2024-02": 2, "2028-02": 1}
    assert result["busiest_days"] == ["2024-02-29"]
    assert result["cities"] == {"Test City": 1}
    assert result["memories"] == [str(first.id), str(video.id)]
    assert result["known_bytes"] == 220
    assert result["unknown_sizes"] == 1
    assert result["potential_savings_bytes"] == 100
    assert result["duplicate_groups"] == result["stacks"] == [[str(first.id), str(second.id)]]
    assert result["live_photos"] == [{"image_id": str(first.id), "video_id": str(video.id)}]
