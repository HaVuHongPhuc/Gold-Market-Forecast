from datetime import UTC, datetime


def as_utc(value: datetime | str) -> datetime:
    """Normalize an explicit timestamp to UTC."""
    stamp = datetime.fromisoformat(value.strip()) if isinstance(value, str) else value
    if stamp.utcoffset() is None:
        raise ValueError("timestamp must include a time zone")
    return stamp.astimezone(UTC)


def utc_text(value: datetime | str) -> str:
    return as_utc(value).isoformat(timespec="microseconds").replace("+00:00", "Z")


def now_utc() -> datetime:
    return datetime.now(UTC)

