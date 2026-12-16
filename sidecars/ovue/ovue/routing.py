"""Where a message goes: parse `message.to` and pick the target agents."""

from dataclasses import dataclass
from typing import List, Optional, Tuple

from .registry.identity import Registry, resolve_handle, resolve_handles, role_label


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


def parse_route(raw_to, registry: Registry) -> Optional[Route]:
    """Build a Route from `message.to`; `None` means start a new conversation."""
    if raw_to is None:
        return None

    if isinstance(raw_to, str):
        if not raw_to.strip():
            return None
        return Route(conversations=(resolve_handle(raw_to, registry.agent_handles, "target agent"),))

    if not isinstance(raw_to, dict):
        raise ValueError("'message.to' must be a string, object, or null")

    conversations = resolve_handles(
        raw_to.get("conversations"), registry.agent_handles, "target agent", "message.to.conversations"
    )
    roles = resolve_handles(raw_to.get("roles"), registry.role_handles, "role", "message.to.roles")
    projects = resolve_handles(
        raw_to.get("projects"), registry.project_handles, "project", "message.to.projects"
    )
    if not (conversations or roles or projects):
        raise ValueError("'message.to' must include at least one of 'conversations', 'roles', or 'projects'")

    raw_exclude = raw_to.get("exclude")
    if raw_exclude is None:
        exclude = Exclusions()
    elif isinstance(raw_exclude, dict):
        exclude = Exclusions(
            conversations=tuple(resolve_handles(
                raw_exclude.get("conversations"), registry.agent_handles,
                "excluded agent", "message.to.exclude.conversations")),
            roles=tuple(resolve_handles(
                raw_exclude.get("roles"), registry.role_handles,
                "excluded role", "message.to.exclude.roles")),
            projects=tuple(resolve_handles(
                raw_exclude.get("projects"), registry.project_handles,
                "excluded project", "message.to.exclude.projects")),
        )
    else:
        raise ValueError("'message.to.exclude' must be an object")

    return Route(tuple(conversations), tuple(roles), tuple(projects), exclude)


def select_targets(route: Route, registry: Registry, sender: Optional[str] = None) -> List[dict]:
    """Agents matching the route: roles AND projects, plus named conversations, minus exclusions."""
    by_conversation = {a["conversation_id"]: a for a in registry.agents if a.get("conversation_id")}

    targets = {}
    if route.roles or route.projects:
        for agent in registry.agents:
            cid = agent.get("conversation_id")
            if not cid:
                continue
            if route.roles and agent.get("role_id") not in route.roles:
                continue
            if route.projects and agent.get("project_id") not in route.projects:
                continue
            targets[cid] = agent
    for cid in route.conversations:
        targets.setdefault(cid, by_conversation.get(cid, {"conversation_id": cid}))

    skip_conversations = set(route.exclude.conversations)
    if sender:
        skip_conversations.add(sender)
    skip_roles = set(route.exclude.roles)
    skip_projects = set(route.exclude.projects)

    return [
        agent for cid, agent in targets.items()
        if cid not in skip_conversations
        and agent.get("role_id") not in skip_roles
        and agent.get("project_id") not in skip_projects
    ]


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
