"""Who exists: agents, roles and projects, and the `@handle` names for them."""

from dataclasses import dataclass, field
import json
import os
import re
from typing import Dict, List, Optional

from .config import Config

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")


def is_valid_id(value: str) -> bool:
    return isinstance(value, str) and bool(ID_RE.fullmatch(value))


def role_label(name: str) -> str:
    """Format the shared role names for display."""
    return name.upper() if name.lower() in ("po", "qa", "tpm") else name[:1].upper() + name[1:]


@dataclass(frozen=True)
class Registry:
    agents: List[dict] = field(default_factory=list)
    agent_handles: Dict[str, str] = field(default_factory=dict)
    role_handles: Dict[str, str] = field(default_factory=dict)
    project_handles: Dict[str, str] = field(default_factory=dict)
    role_names: Dict[str, str] = field(default_factory=dict)
    project_names: Dict[str, str] = field(default_factory=dict)

    def display_name(self, kind: str, value: str) -> str:
        """Return a registered display name without exposing routing IDs."""
        handles = getattr(self, f"{kind}_handles")
        if kind == "agent":
            try:
                agent = registered_agent(self, value)
            except ValueError:
                return ""
            name = agent.get("name", "")
        else:
            name = getattr(self, f"{kind}_names").get(value, "")
        name = name.strip() if isinstance(name, str) else ""
        if name and name != value and handles.get(name.lower()) == value and name.isprintable():
            return name
        # Also support registries constructed with handle maps alone.
        matches = [name for name, target in handles.items() if target == value]
        return (matches[0] if kind != "agent" and len(matches) == 1
                and matches[0] != value and matches[0].isprintable() else "")


def _read_json(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _handles(items: List[dict], id_key: str) -> Dict[str, str]:
    """Map unique lower-cased names to ids. Ambiguous names cannot be addressed."""
    out, duplicates = {}, set()
    for item in items:
        if not isinstance(item, dict):
            continue
        name, value = item.get("name"), item.get(id_key)
        if not isinstance(name, str) or not isinstance(value, str):
            continue
        name, value = name.strip().lower(), value.strip()
        if name and value:
            if name in out:
                duplicates.add(name)
            out[name] = value
    return {name: value for name, value in out.items() if name not in duplicates}


def _display_names(items: List[dict], id_key: str) -> Dict[str, str]:
    """Keep the registered spelling of unambiguous handles."""
    handles = _handles(items, id_key)
    names = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        name, value = item.get("name"), item.get(id_key)
        if isinstance(name, str) and isinstance(value, str):
            name, value = name.strip(), value.strip()
            if handles.get(name.lower()) == value:
                names[value] = name
    return names


def target_harness(agent: dict) -> str:
    """Resolve legacy entries to Antigravity and reject inconsistent identities."""
    cid, sid = agent.get("conversation_id"), agent.get("session_id")
    if sid is not None and sid != cid:
        raise ValueError("Roster session_id and conversation_id disagree")
    harness = agent.get("harness", "antigravity")
    if harness not in ("antigravity", "codex", "antigravity-remote"):
        raise ValueError("Unsupported agent harness")
    return harness


def find_registered_agent(registry: Registry, conversation_id: str) -> Optional[dict]:
    matches = [a for a in registry.agents if a.get("conversation_id") == conversation_id]
    if len(matches) > 1:
        raise ValueError("Ambiguous registered conversation_id")
    return matches[0] if matches else None


def registered_agent(registry: Registry, conversation_id: str) -> dict:
    # Raw unregistered IDs retain the legacy Antigravity existence check.
    return find_registered_agent(registry, conversation_id) or {"conversation_id": conversation_id}


def load_registry(config: Config) -> Registry:
    """Read roster, roles and projects fresh, so edits apply without a restart."""
    try:
        with open(config.roster_path, encoding="utf-8") as fh:
            roster = json.load(fh)
        raw_agents = roster["agents"]
        if not isinstance(raw_agents, list) or not all(isinstance(a, dict) for a in raw_agents):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError("Agent roster is unavailable or invalid") from None
    # Keep conversation_id as the routing key for existing callers and handles.
    agents = []
    for raw in raw_agents:
        agent = dict(raw)
        if "conversation_id" not in agent and "session_id" in agent:
            agent["conversation_id"] = agent["session_id"]
        if not is_valid_id(agent.get("conversation_id")):
            raise ValueError("Agent roster contains an invalid conversation_id")
        agents.append(agent)
    roles = _read_json(config.roles_path).get("roles", [])
    projects = []
    if os.path.isdir(config.projects_dir):
        for fname in sorted(os.listdir(config.projects_dir)):
            if fname.endswith(".json"):
                projects.append(_read_json(os.path.join(config.projects_dir, fname)))
    return Registry(
        agents=agents,
        agent_handles=_handles(agents, "conversation_id"),
        role_handles=_handles(roles, "id"),
        project_handles=_handles(projects, "id"),
        role_names=_display_names(roles, "id"),
        project_names=_display_names(projects, "id"),
    )


def resolve_handle(value: str, handles: Dict[str, str], label: str) -> str:
    """Turn `@name` into its id; pass a raw id through after validating it."""
    val = value.strip()
    if val.startswith("@"):
        key = val[1:].strip().lower()
        if not key or key not in handles:
            raise ValueError(f"Unknown {label} handle '{val}'")
        return handles[key]
    if not is_valid_id(val):
        raise ValueError(f"Invalid {label} '{val}'")
    return val


def resolve_handles(values, handles: Dict[str, str], label: str, field_name: str) -> List[str]:
    """Resolve a list of `@handle` or raw ids; `None` means an empty list."""
    if values is None:
        return []
    if not isinstance(values, list):
        raise ValueError(f"'{field_name}' must be an array")
    resolved = []
    for item in values:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"Every item in '{field_name}' must be a non-empty string")
        resolved.append(resolve_handle(item, handles, label))
    return resolved
