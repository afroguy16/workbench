"""Host-backed agent registration delegated to the shared `register_me.py` script."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Optional, Tuple

from .antigravity_remote import is_valid_conversation_id
from .config import Config
from .registry.identity import is_valid_id

HARNESSES = ("antigravity", "codex", "antigravity-remote")
MAX_FIELD_LEN = 128


@dataclass(frozen=True)
class RegistrationRequest:
    role: str
    harness: str
    conversation_id: str
    project_id: Optional[str] = None
    workspace_path: Optional[str] = None


def _clean_text(value, field_name: str, required: bool = False) -> Optional[str]:
    if value is None:
        if required:
            raise ValueError(f"'{field_name}' is required")
        return None
    if not isinstance(value, str):
        raise ValueError(f"'{field_name}' must be a string")
    text = value.strip()
    if not text:
        if required:
            raise ValueError(f"'{field_name}' must be a non-empty string")
        return None
    if len(text) > MAX_FIELD_LEN or not text.isprintable() or any(ch in text for ch in ("\r", "\n", "\x00")):
        raise ValueError(f"'{field_name}' is invalid")
    if text.startswith("-"):
        raise ValueError(f"'{field_name}' must not start with '-'")
    return text


def _clean_workspace(value) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("'workspace_path' must be a string")
    text = value.strip()
    if not text:
        raise ValueError("'workspace_path' must be a non-empty absolute path")
    if any(ch in text for ch in ("\r", "\n", "\x00")) or not os.path.isabs(text) or text.startswith("-"):
        raise ValueError("'workspace_path' must be an absolute path")
    return text


def parse_request(raw_body: bytes) -> RegistrationRequest:
    """Validate incoming `POST /agents/register` JSON body."""
    text = raw_body.decode("utf-8")
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("JSON body must be an object")

    role = _clean_text(data.get("role"), "role", required=True)
    harness = _clean_text(data.get("harness"), "harness", required=True)
    if harness not in HARNESSES:
        raise ValueError("Unsupported 'harness'")

    has_cid = data.get("conversation_id") is not None
    has_sid = data.get("session_id") is not None
    if has_cid and has_sid:
        raise ValueError("Provide only one of 'conversation_id' and 'session_id'")
    if has_cid:
        conversation_id = _clean_text(data.get("conversation_id"), "conversation_id", required=True)
    elif has_sid:
        conversation_id = _clean_text(data.get("session_id"), "session_id", required=True)
    else:
        raise ValueError("'conversation_id' (or 'session_id') is required")

    if harness == "codex" and not is_valid_conversation_id(conversation_id):
        raise ValueError("Codex session_id must be a UUID")
    if harness == "antigravity-remote" and not is_valid_conversation_id(conversation_id):
        raise ValueError("Antigravity remote conversation_id must be a UUID")
    if harness == "antigravity" and not is_valid_id(conversation_id):
        raise ValueError("Invalid 'conversation_id'")

    project_id = _clean_text(data.get("project_id"), "project_id", required=False)
    workspace_path = _clean_workspace(data.get("workspace_path"))
    if harness == "codex" and workspace_path is None:
        raise ValueError("'workspace_path' is required for codex")
    if project_id is None and workspace_path is None:
        raise ValueError("'project_id' or 'workspace_path' is required")

    return RegistrationRequest(
        role=role,
        harness=harness,
        conversation_id=conversation_id,
        project_id=project_id,
        workspace_path=workspace_path,
    )


def _resolve_script(config: Config) -> Path:
    if config.register_me_path:
        return Path(os.path.expanduser(config.register_me_path))
    return Path(os.path.expanduser(config.roster_path)).parent / "register_me.py"


def _map_error(stderr: str) -> Tuple[int, dict]:
    error_code = ""
    raw_error = ""
    try:
        parsed = json.loads(stderr)
        if isinstance(parsed, dict):
            error_code = str(parsed.get("error_code") or "").strip().lower()
            raw_error = str(parsed.get("error") or "").strip()
    except ValueError:
        pass

    lowered = raw_error.lower()
    if error_code == "invalid_input":
        if "workspace" in lowered:
            return 400, {"ok": False, "error": "Codex workspace must be an existing directory"}
        if "uuid" in lowered:
            return 400, {"ok": False, "error": "Session ID must be a valid UUID"}
        return 400, {"ok": False, "error": "Invalid registration request"}
    if error_code == "not_found" or "unknown role" in lowered or "unknown project" in lowered or "matches workspace" in lowered:
        if "role" in lowered:
            return 404, {"ok": False, "error": "Unknown role"}
        if "project" in lowered or "workspace" in lowered:
            return 404, {"ok": False, "error": "Unknown project"}
        return 404, {"ok": False, "error": "Unknown role or project"}
    if error_code == "conflict" or "already registered" in lowered or "no unused names" in lowered or "ambiguous" in lowered:
        if "no unused names" in lowered:
            return 409, {"ok": False, "error": "No unused agent names available"}
        if "different harness" in lowered:
            return 409, {"ok": False, "error": "Session ID is already registered under a different harness"}
        if "different role" in lowered:
            return 409, {"ok": False, "error": "Session ID is already registered under a different role"}
        if "different project" in lowered:
            return 409, {"ok": False, "error": "Session ID is already registered under a different project"}
        if "different workspace" in lowered:
            return 409, {"ok": False, "error": "Session ID is already registered under a different workspace"}
        if "ambiguous project" in lowered:
            return 409, {"ok": False, "error": "Ambiguous project selector"}
        if "already registered" in lowered:
            return 409, {"ok": False, "error": "Session ID is already registered"}
        return 409, {"ok": False, "error": "Registration conflict"}
    if error_code == "unavailable":
        return 503, {"ok": False, "error": "Agent registration service is unavailable"}
    return 503, {"ok": False, "error": "Agent registration failed"}


def register_agent(req: RegistrationRequest, config: Config, timeout: float = 15.0) -> Tuple[int, dict]:
    """Delegate atomic, idempotent registration to host `register_me.py` and return safe identity fields."""
    script_path = _resolve_script(config)
    roster_path = Path(os.path.expanduser(config.roster_path))
    roles_path = Path(os.path.expanduser(config.roles_path))
    agents_dir = roster_path.parent
    projects_dir = Path(os.path.expanduser(config.projects_dir))

    if (
        not script_path.is_file()
        or not agents_dir.is_dir()
        or not roster_path.is_file()
        or not roles_path.is_file()
    ):
        return 503, {"ok": False, "error": "Agent registration service is unavailable"}

    cmd = [
        sys.executable,
        str(script_path),
        "--idempotent",
        f"--role={req.role}",
        f"--harness={req.harness}",
        f"--conversation-id={req.conversation_id}",
        f"--agents-dir={agents_dir}",
        f"--roster-path={roster_path}",
        f"--roles-path={roles_path}",
        f"--projects-dir={projects_dir}",
    ]
    if req.project_id is not None:
        cmd.append(f"--project-id={req.project_id}")
    if req.workspace_path is not None:
        cmd.append(f"--workspace={req.workspace_path}")

    try:
        completed = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return 503, {"ok": False, "error": "Agent registration timed out"}
    except OSError:
        return 503, {"ok": False, "error": "Agent registration service is unavailable"}

    if completed.returncode != 0:
        return _map_error(completed.stderr)

    try:
        data = json.loads(completed.stdout)
    except ValueError:
        return 503, {"ok": False, "error": "Agent registration service returned an invalid response"}

    if not isinstance(data, dict) or data.get("ok") is not True:
        return 503, {"ok": False, "error": "Agent registration service returned an invalid response"}

    required_fields = (
        "name", "role", "role_id", "project", "project_id",
        "harness", "conversation_id", "role_doc", "policies",
    )
    for key in required_fields:
        val = data.get(key)
        if not isinstance(val, str) or not val.strip():
            return 503, {"ok": False, "error": "Agent registration service returned an invalid response"}

    already = bool(data.get("already_registered", False))
    # Strict allowlist: never return host paths (profile_path, workspace_path, roster_dir),
    # secrets, full profile dumps, or other agents' roster entries.
    return 200, {
        "ok": True,
        "registered": not already,
        "already_registered": already,
        "name": data["name"],
        "role": data["role"],
        "role_id": data["role_id"],
        "project": data["project"],
        "project_id": data["project_id"],
        "harness": data["harness"],
        "conversation_id": data["conversation_id"],
        "role_doc": data["role_doc"],
        "policies": data["policies"],
    }
