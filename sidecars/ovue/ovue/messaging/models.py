"""Values shared by message parsing, routing and rendering."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, Tuple


@dataclass(frozen=True)
class Exclusions:
    conversations: Tuple[str, ...] = ()
    roles: Tuple[str, ...] = ()
    projects: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Route:
    conversations: Tuple[str, ...] = ()
    roles: Tuple[str, ...] = ()
    projects: Tuple[str, ...] = ()
    exclude: Exclusions = Exclusions()

    @property
    def is_direct(self) -> bool:
        """One named conversation and no role or project filter."""
        return len(self.conversations) == 1 and not self.roles and not self.projects


@dataclass(frozen=True)
class Caller:
    name: Optional[str] = None
    type: Optional[str] = None
    role: Optional[str] = None


def utc_timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class Message:
    prompt: str
    route: Optional[Route] = None
    caller: Optional[Caller] = None
    sender: Optional[str] = None
    sent_at: str = field(default_factory=utc_timestamp)
