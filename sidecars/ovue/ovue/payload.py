"""What was sent: parse and validate the request body into a Message."""

from dataclasses import dataclass
import json
from typing import Optional

from .registry.identity import Registry, find_registered_agent, resolve_handle, role_label
from .routing import Route, audience_exclusions, audience_label, parse_route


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

    def outgoing_prompt(self, registry: Registry) -> str:
        """Render the same sender and original audience for every harness."""
        lines = []
        if self.sender:
            agent = find_registered_agent(registry, self.sender)
            if agent is not None:
                name = registry.display_name("agent", self.sender)
                if not name:
                    raise ValueError("Registered sender has no unique handle")
                role_id = agent.get("role_id")
                role = registry.display_name("role", role_id) if isinstance(role_id, str) else ""
                if not role:
                    raise ValueError("Registered sender role is missing or unknown")
                lines.append(f"From: @{name} ({role_label(role)})")
        if self.route:
            audience = audience_label(self.route, registry)
            if audience:
                lines.append(f"To: {audience}")
            exclusions = audience_exclusions(self.route, registry, self.sender)
            if exclusions:
                lines.append(f"Except: {exclusions}")
        if self.caller:
            parts = []
            for key in ("name", "type", "role"):
                value = getattr(self.caller, key)
                if value:
                    parts.append(f"{key}={' '.join(value.split())}")
            if parts:
                lines.append(f"Caller: {', '.join(parts)}")
        if not lines:
            return self.prompt
        return "\n".join(lines) + "\n\n" + self.prompt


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
