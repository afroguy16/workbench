"""Who exists: agents, roles and projects, and the `@handle` names for them."""

from dataclasses import dataclass, field
import json
import os
import re
from typing import Dict, List

from .config import Config

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")


def is_valid_id(value: str) -> bool:
    return bool(ID_RE.match(value))


@dataclass(frozen=True)
class Registry:
    agents: List[dict] = field(default_factory=list)
    agent_handles: Dict[str, str] = field(default_factory=dict)
    role_handles: Dict[str, str] = field(default_factory=dict)
    project_handles: Dict[str, str] = field(default_factory=dict)


def _read_json(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _handles(items: List[dict], id_key: str) -> Dict[str, str]:
    """Map lower-cased `name` to its id for every item that has both."""
    out = {}
    for item in items:
        name = (item.get("name") or "").strip().lower()
        value = (item.get(id_key) or "").strip()
        if name and value:
            out[name] = value
    return out


def load_registry(config: Config) -> Registry:
    """Read roster, roles and projects fresh, so edits apply without a restart."""
    agents = _read_json(config.roster_path).get("agents", [])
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
