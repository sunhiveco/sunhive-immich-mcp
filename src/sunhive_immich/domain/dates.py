from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sunhive_immich.domain.photos import Unavailable


def interval(
    start: date | None,
    end: date | None,
    relative: str | None,
    zone: str | None,
    *,
    now: datetime | None = None,
) -> tuple[datetime | None, datetime | None]:
    """Inclusive local calendar dates become a half-open UTC interval."""
    if not (start or end or relative):
        return None, None
    if not zone or (relative and (start or end)):
        raise Unavailable
    try:
        tz = ZoneInfo(zone)
        today = (now or datetime.now(UTC)).astimezone(tz).date()
        if relative == "last_night":
            return (
                datetime.combine(today - timedelta(days=1), time(18), tz).astimezone(UTC),
                datetime.combine(today, time(6), tz).astimezone(UTC),
            )
        if relative:
            days = {"today": 0, "yesterday": 1, "last_7_days": 6, "last_30_days": 29}[relative]
            start = today - timedelta(days=days)
            end = start if relative == "yesterday" else today
        return (
            datetime.combine(start, time.min, tz).astimezone(UTC) if start else None,
            datetime.combine(end + timedelta(days=1), time.min, tz).astimezone(UTC)
            if end
            else None,
        )
    except (KeyError, ZoneInfoNotFoundError, ValueError, OverflowError):
        raise Unavailable from None
