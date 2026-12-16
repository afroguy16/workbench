"""Delivery results shared by harness adapters."""

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Delivery:
    ok: bool
    conversation_id: Optional[str] = None
    error: Optional[str] = None
    message_id: Optional[str] = None


@dataclass(frozen=True)
class MetadataLookup:
    ok: bool
    metadata: Optional[dict] = None
    error: Optional[str] = None
