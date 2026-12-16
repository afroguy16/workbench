"""Values shared by message parsing, routing and rendering."""

from dataclasses import dataclass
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


@dataclass(frozen=True)
class Message:
    prompt: str
    route: Optional[Route] = None
    caller: Optional[Caller] = None
    sender: Optional[str] = None
