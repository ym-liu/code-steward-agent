from datetime import UTC, datetime


def format_time(time: datetime) -> str:
    """Format as UTC, so times sort correctly as text."""
    if time.tzinfo is None:
        raise ValueError(f"time must have a timezone, got {time}")
    return time.astimezone(UTC).isoformat()


def parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text)
