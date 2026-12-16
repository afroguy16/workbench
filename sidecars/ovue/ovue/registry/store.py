"""Load a fresh registry snapshot from the shared files."""

import json
import os

from ..config import Config
from .identity import Registry, _display_names, _handles, is_valid_id


def _read_json(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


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


def empty_registry() -> Registry:
    """Snapshot used for legacy new-conversation requests when the roster is unavailable."""
    return Registry()
