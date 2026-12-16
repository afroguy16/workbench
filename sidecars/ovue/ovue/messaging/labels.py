"""Render the original audience and sender consistently across harnesses."""

from typing import Optional

from ..registry.identity import Registry, find_registered_agent, role_label
from .models import Message, Route
from .routing import select_targets


def render_prompt(message: Message, registry: Registry) -> str:
    """Render the same sender and original audience for every harness."""
    lines = []
    if message.sender:
        agent = find_registered_agent(registry, message.sender)
        if agent is not None:
            name = registry.display_name("agent", message.sender)
            if not name:
                raise ValueError("Registered sender has no unique handle")
            role_id = agent.get("role_id")
            role = registry.display_name("role", role_id) if isinstance(role_id, str) else ""
            if not role:
                raise ValueError("Registered sender role is missing or unknown")
            lines.append(f"From: @{name} ({role_label(role)})")
    if message.route:
        audience = audience_label(message.route, registry)
        if audience:
            lines.append(f"To: {audience}")
        exclusions = audience_exclusions(message.route, registry, message.sender)
        if exclusions:
            lines.append(f"Except: {exclusions}")
    if message.caller:
        parts = []
        for key in ("name", "type", "role"):
            value = getattr(message.caller, key)
            if value:
                parts.append(f"{key}={' '.join(value.split())}")
        if parts:
            lines.append(f"Caller: {', '.join(parts)}")
    if not lines:
        return message.prompt
    return "\n".join(lines) + "\n\n" + message.prompt


def _selector_label(registry: Registry, kind: str, value: str, fallback: str) -> str:
    name = registry.display_name(kind, value)
    if not name:
        return fallback
    if kind == "role":
        name = role_label(name)
    return f"@{name}"


def audience_label(route: Route, registry: Registry) -> str:
    """Describe the requested selectors before expansion and exclusions."""
    def label(kind: str, value: str, fallback: str) -> str:
        return _selector_label(registry, kind, value, fallback)

    named = [label("agent", cid, "unregistered conversation") for cid in route.conversations]
    roles = [label("role", rid, "unknown role") for rid in route.roles]
    projects = [label("project", pid, "unknown project") for pid in route.projects]
    group = ", ".join(roles) or "agents"
    if projects:
        group += " in " + ", ".join(projects)
    if roles or projects:
        named.append(group)
    return ", ".join(named)


def audience_exclusions(route: Route, registry: Registry, sender: Optional[str]) -> str:
    """Show requested exclusions and the sender when selected by the route."""
    excluded = [_selector_label(registry, "agent", cid, "unregistered conversation")
                for cid in route.exclude.conversations]
    excluded += ["role " + _selector_label(registry, "role", rid, "unknown role")
                 for rid in route.exclude.roles]
    excluded += ["project " + _selector_label(registry, "project", pid, "unknown project")
                 for pid in route.exclude.projects]
    requested = Route(route.conversations, route.roles, route.projects)
    if sender and sender not in route.exclude.conversations and any(
        agent["conversation_id"] == sender for agent in select_targets(requested, registry)
    ):
        excluded.append("sender " + _selector_label(registry, "agent", sender, "unregistered conversation"))
    return ", ".join(excluded)
