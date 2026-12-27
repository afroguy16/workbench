"""Shared UTC timestamp and atomic private JSON storage helpers for wakeup modules."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from typing import Optional


def now_utc() -> datetime:
    """Return the current UTC datetime."""
    return datetime.now(timezone.utc)


def timestamp(value: datetime) -> str:
    """Format a datetime as a UTC ISO 8601 string ending in Z."""
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_timestamp(value: object, field: str = "timestamp", error_cls: type[Exception] = ValueError) -> datetime:
    """Parse a timezone-aware ISO 8601 timestamp into UTC."""
    if not isinstance(value, str):
        raise error_cls(f"'{field}' must be an ISO 8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise error_cls(f"'{field}' must be an ISO 8601 timestamp") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise error_cls(f"'{field}' must include a timezone")
    return parsed.astimezone(timezone.utc)


def parse_optional_timestamp(
    value: object, field: str = "timestamp", error_cls: type[Exception] = ValueError
) -> Optional[datetime]:
    """Parse an optional ISO 8601 timestamp, returning None when value is None."""
    if value is None:
        return None
    return parse_timestamp(value, field=field, error_cls=error_cls)


def atomic_write_json(path: Path, data: object, prefix: str = ".ovue-", compact: bool = False) -> None:
    """Atomically write JSON with 0600 file permissions and fsync."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    kwargs = {"ensure_ascii": False}
    if compact:
        kwargs["separators"] = (",", ":")
    payload = json.dumps(data, **kwargs)
    fd, temp_path = tempfile.mkstemp(prefix=prefix, dir=str(path.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
        os.chmod(path, 0o600)
    finally:
        try:
            os.unlink(temp_path)
        except FileNotFoundError:
            pass
