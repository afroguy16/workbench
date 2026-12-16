"""Parse and validate Ovue request bodies."""

import json
from typing import Optional

from ..registry.identity import Registry, resolve_handle
from .models import Caller, Message
from .routing import parse_route


def _optional_text(value, field_name: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"'{field_name}' must be a string")
    return value.strip() or None


def _parse_caller(raw) -> Optional[Caller]:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("'id' must be an object")
    return Caller(
        name=_optional_text(raw.get("name"), "id.name"),
        type=_optional_text(raw.get("type"), "id.type"),
        role=_optional_text(raw.get("role"), "id.role"),
    )


def parse_message(raw_body: bytes, content_type: str, registry: Registry) -> Message:
    """Accept `{id, message: {from, to, prompt}}`, the legacy `{prompt, conversation_id}`, or plain text."""
    text = raw_body.decode("utf-8")
    caller = None
    sender = None
    raw_to = None

    if "application/json" in (content_type or "").lower() or text.lstrip().startswith("{"):
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        caller = _parse_caller(data.get("id"))

        raw_message = data.get("message")
        if raw_message is not None:
            if not isinstance(raw_message, dict):
                raise ValueError("'message' must be an object")
            prompt = raw_message.get("prompt")
            raw_to = raw_message.get("to")
            raw_from = _optional_text(raw_message.get("from"), "message.from")
            if raw_from:
                sender = resolve_handle(raw_from, registry.agent_handles, "source agent")
        else:
            prompt = data.get("prompt")
            raw_to = data.get("conversation_id")
    else:
        prompt = text

    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("'message.prompt' (or 'prompt') must be a non-empty string")

    return Message(
        prompt=prompt.strip(),
        route=parse_route(raw_to, registry),
        caller=caller,
        sender=sender,
    )
