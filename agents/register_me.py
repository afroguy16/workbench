#!/usr/bin/env python3
"""Claim an agent name, create a profile, and register in roster.json.

Author: Ovie (Antigravity Agent) · Driver: Jonathan
Updated 22 Dec 2026 by Ima (Antigravity Agent) · Driver: Jonathan: added antigravity-remote harness and --project-id support.
Updated 22 Dec 2026 by Ima (Antigravity Agent) · Driver: Jonathan: preserved retired and archived names and added --idempotent registration support.
Updated 23 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: refresh CLI runtime registration during identity recovery.
"""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Optional, Set, Tuple

ROW_RE = re.compile(
    r"^\|\s*(\d+)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*Not Taken\s*\|\s*[^|]*\|\s*$"
)
UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
HARNESSES = ("antigravity", "codex", "antigravity-remote")
ARCHIVE_DIRS = ("profiles", "archive", "archived_profiles", "retired")
DEFAULT_POLICIES_URL = (
    "https://raw.githubusercontent.com/afroguy16/workbench/main/skills/workbench-policies/SKILL.md"
)


class _CodedError(ValueError):
    """ValueError carrying a machine-readable error_code for HTTP callers."""

    def __init__(self, message: str, error_code: str):
        super().__init__(message)
        self.error_code = error_code


class _PoolExhaustedError(RuntimeError):
    """Raised when no vacant names remain in agent_names.md."""

    error_code = "conflict"


def _resolve_role(raw_role: str, roles_path: Path) -> Tuple[str, str, str]:
    data = json.loads(roles_path.read_text(encoding="utf-8"))
    key = raw_role.strip().lstrip("@").lower()
    for role in data.get("roles", []):
        if role.get("name", "").lower() == key or role.get("id", "").lower() == key:
            role_doc = (role.get("role_doc") or "").strip()
            if not role_doc:
                raise _CodedError(
                    f"Role '{role['name']}' in {roles_path} is missing required 'role_doc'",
                    "unavailable",
                )
            return role["id"], role["name"], role_doc
    raise _CodedError(f"Unknown role '{raw_role}' in {roles_path}", "not_found")


def _resolve_project(workspace: Path, projects_dir: Path) -> Tuple[str, str]:
    target_uri = workspace.resolve().as_uri().rstrip("/")
    if projects_dir.is_dir():
        for pfile in sorted(projects_dir.glob("*.json")):
            try:
                proj = json.loads(pfile.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            resources = proj.get("projectResources", {}).get("resources", [])
            for res in resources:
                folder_uri = (
                    res.get("folderUri")
                    or res.get("gitFolder", {}).get("folderUri")
                    or res.get("folder", {}).get("folderUri")
                    or ""
                ).rstrip("/")
                if folder_uri and (target_uri == folder_uri or target_uri.startswith(folder_uri + "/")):
                    return proj["id"], proj["name"]
    raise _CodedError(f"No project in {projects_dir} matches workspace '{workspace}'", "not_found")


def _resolve_project_by_id(raw_project: str, projects_dir: Path) -> Tuple[str, str]:
    key = raw_project.strip().lstrip("@").lower()
    if not key:
        raise _CodedError("Project ID must be a non-empty string", "invalid_input")
    id_matches = []
    name_matches = []
    if projects_dir.is_dir():
        for pfile in sorted(projects_dir.glob("*.json")):
            try:
                proj = json.loads(pfile.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(proj, dict):
                continue
            pid = str(proj.get("id") or "").strip()
            pname = str(proj.get("name") or "").strip()
            if not pid or not pname:
                continue
            if pid.lower() == key:
                id_matches.append((pid, pname))
            elif pname.lower() == key:
                name_matches.append((pid, pname))
    if len(id_matches) == 1:
        return id_matches[0]
    if len(id_matches) > 1:
        raise _CodedError(f"Ambiguous project ID '{raw_project}' in {projects_dir}", "conflict")
    if len(name_matches) == 1:
        return name_matches[0]
    if len(name_matches) > 1:
        raise _CodedError(f"Ambiguous project name '{raw_project}' in {projects_dir}", "conflict")
    raise _CodedError(f"Unknown project '{raw_project}' in {projects_dir}", "not_found")


def _reserved_names(roster: list, agents_dir: Path, profiles: Path) -> Set[str]:
    """Collect active, existing-profile, and archived/retired names that must never be recycled."""
    reserved = {str(agent.get("name", "")).strip().lower() for agent in roster if agent.get("name")}
    dirs = [profiles] + [agents_dir / dirname for dirname in ARCHIVE_DIRS if dirname != "profiles"]
    for directory in dirs:
        if not directory.is_dir():
            continue
        for path in directory.rglob("*.json"):
            if path.is_file():
                reserved.add(path.stem.lower())
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if isinstance(data, dict):
                    raw_name = data.get("name")
                    if isinstance(raw_name, str) and raw_name.strip():
                        reserved.add(raw_name.strip().lower())
                    archived_agents = data.get("agents")
                    if isinstance(archived_agents, list):
                        for item in archived_agents:
                            if isinstance(item, dict) and isinstance(item.get("name"), str):
                                item_name = item["name"].strip().lower()
                                if item_name:
                                    reserved.add(item_name)
    return reserved


def _next_name(names_path: Path, role_name: str, roster: list, profiles: Path,
               agents_dir: Optional[Path] = None):
    lines = names_path.read_text(encoding="utf-8").splitlines(keepends=True)
    used = _reserved_names(roster, agents_dir or profiles.parent, profiles)
    for idx, line in enumerate(lines):
        match = ROW_RE.match(line.strip("\r\n"))
        if match:
            num, name, region = match.group(1), match.group(2).strip(), match.group(3).strip()
            if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
                raise _CodedError("Invalid name in agent name pool", "unavailable")
            if name.lower() in used:
                continue
            lines[idx] = f"| {num} | {name} | {region} | Taken | {role_name} |\n"
            return name, "".join(lines)
    raise _PoolExhaustedError(f"No unused names left in {names_path}")


def _write_atomic(path: Path, content: str) -> None:
    """Replace one file atomically, retaining its existing permissions."""
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as fh:
            temporary = Path(fh.name)
            fh.write(content)
        temporary.chmod(mode)
        os.replace(temporary, path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()


def _validate_identity(harness: str, session_id: str) -> None:
    if harness not in HARNESSES:
        raise _CodedError("Unsupported harness", "invalid_input")
    if not session_id:
        raise _CodedError("A session ID is required", "invalid_input")
    if harness == "codex" and not UUID_RE.fullmatch(session_id):
        raise _CodedError("Codex session ID must be a UUID", "invalid_input")
    if harness == "antigravity-remote" and not UUID_RE.fullmatch(session_id):
        raise _CodedError("Antigravity remote conversation ID must be a UUID", "invalid_input")


def _matches(agent: dict, harness: str, session_id: str) -> bool:
    return (agent.get("harness", "antigravity") == harness
            and str(agent.get("conversation_id") or agent.get("session_id") or "").lower() == session_id.lower())


def register_me(role: str, conversation_id: str, workspace: Path, agents_dir: Path,
                projects_dir: Path, harness: str = "antigravity",
                project_id: Optional[str] = None, idempotent: bool = False,
                roster_path: Optional[Path] = None,
                roles_path: Optional[Path] = None) -> dict:
    _validate_identity(harness, conversation_id)
    roles_path = roles_path if roles_path is not None else agents_dir / "roles.json"
    names_path = agents_dir / "agent_names.md"
    roster_path = roster_path if roster_path is not None else agents_dir / "roster.json"
    agents_dir.mkdir(parents=True, exist_ok=True)

    with open(agents_dir / ".register_me.lock", "a", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh, fcntl.LOCK_EX)
        try:
            roster = json.loads(roster_path.read_text(encoding="utf-8"))
            agents = roster["agents"]
            existing = [
                a for a in agents
                if str(a.get("conversation_id") or a.get("session_id") or "").lower()
                == conversation_id.lower()
            ]
            # Session IDs must be unique across harnesses for Ovue's routing URLs.
            if existing and not idempotent:
                raise _CodedError("Session ID is already registered", "conflict")
            role_id, role_name, role_doc = _resolve_role(role, roles_path)
            resolved_workspace = None
            if harness == "codex":
                try:
                    resolved = workspace.resolve(strict=True)
                    if not resolved.is_dir():
                        raise _CodedError("Codex workspace must be an existing directory", "invalid_input")
                    resolved_workspace = str(resolved)
                except OSError:
                    raise _CodedError("Codex workspace must be an existing directory", "invalid_input") from None
            if project_id is not None:
                resolved_project_id, project_name = _resolve_project_by_id(project_id, projects_dir)
            else:
                resolved_project_id, project_name = _resolve_project(workspace, projects_dir)

            if existing:
                if len(existing) != 1:
                    raise _CodedError("Ambiguous session ID in shared roster", "conflict")
                agent = existing[0]
                if agent.get("harness", "antigravity") != harness:
                    raise _CodedError("Session ID is already registered under a different harness", "conflict")
                if agent.get("role_id") != role_id:
                    raise _CodedError("Session ID is already registered under a different role", "conflict")
                if agent.get("project_id") != resolved_project_id:
                    raise _CodedError("Session ID is already registered under a different project", "conflict")
                if harness == "codex" and agent.get("workspace_path") != resolved_workspace:
                    raise _CodedError("Session ID is already registered under a different workspace", "conflict")
                name = agent.get("name", "")
                if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", name):
                    raise _CodedError("Invalid agent name in roster", "unavailable")
                profile_path = agents_dir / "profiles" / f"{name.lower()}.json"
                return {
                    "ok": True, "already_registered": True, "name": name,
                    "role": f"@{role_name}", "role_id": role_id,
                    "project": f"@{project_name}", "project_id": resolved_project_id,
                    "conversation_id": agent.get("conversation_id") or conversation_id,
                    "harness": harness, "profile_path": str(profile_path),
                    "role_doc": role_doc, "policies": DEFAULT_POLICIES_URL,
                }

            profile_dir = agents_dir / "profiles"
            profile_dir.mkdir(parents=True, exist_ok=True)
            name, names_content = _next_name(names_path, role_name, agents, profile_dir, agents_dir)
            profile_path = profile_dir / f"{name.lower()}.json"
            profile = {
                "name": name, "role": f"@{role_name}", "project": f"@{project_name}",
                "role_doc": role_doc, "policies": DEFAULT_POLICIES_URL,
                "roster_dir": str(agents_dir),
            }
            entry = {
                "name": name, "conversation_id": conversation_id, "harness": harness,
                "role_id": role_id, "project_id": resolved_project_id,
            }
            if harness == "codex":
                entry["workspace_path"] = resolved_workspace
            agents.append(entry)
            # All writers hold the same lock. Restore prior files if a write fails.
            old_roster = roster_path.read_text(encoding="utf-8")
            old_names = names_path.read_text(encoding="utf-8")
            try:
                _write_atomic(profile_path, json.dumps(profile, indent=2) + "\n")
                _write_atomic(roster_path, json.dumps(roster, indent=2) + "\n")
                _write_atomic(names_path, names_content)
            except OSError:
                _write_atomic(roster_path, old_roster)
                _write_atomic(names_path, old_names)
                profile_path.unlink(missing_ok=True)
                raise
        finally:
            fcntl.flock(lock_fh, fcntl.LOCK_UN)

    return {
        "ok": True, "already_registered": False, "name": name,
        "role": f"@{role_name}", "role_id": role_id,
        "project": f"@{project_name}", "project_id": resolved_project_id,
        "conversation_id": conversation_id, "harness": harness,
        "profile_path": str(profile_path), "role_doc": role_doc, "policies": DEFAULT_POLICIES_URL,
    }


def recover_identity(harness: str, session_id: str, agents_dir: Path,
                     roster_path: Optional[Path] = None) -> dict:
    """Read the unique matching roster entry and its existing profile under the lock."""
    _validate_identity(harness, session_id)
    if not agents_dir.is_dir():
        raise _CodedError("Agent registry directory is unavailable", "unavailable")
    resolved_roster = roster_path if roster_path is not None else agents_dir / "roster.json"
    with open(agents_dir / ".register_me.lock", "a", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh, fcntl.LOCK_SH)
        try:
            roster = json.loads(resolved_roster.read_text(encoding="utf-8"))
            matches = [a for a in roster["agents"] if _matches(a, harness, session_id)]
            if len(matches) != 1:
                raise _CodedError("Identity not found or ambiguous in shared roster", "not_found")
            agent = matches[0]
            if (agent.get("session_id") is not None
                    and agent.get("conversation_id") is not None
                    and agent["session_id"] != agent["conversation_id"]):
                raise _CodedError("Roster session_id and conversation_id disagree", "conflict")
            name = agent.get("name", "")
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", name):
                raise _CodedError("Invalid agent name in roster", "unavailable")
            profile_path = agents_dir / "profiles" / f"{name.lower()}.json"
            profile = json.loads(profile_path.read_text(encoding="utf-8"))
            if profile.get("name") != name:
                raise _CodedError("Profile does not match roster identity", "conflict")
            return {"ok": True, "harness": harness, "conversation_id": session_id,
                    "role_id": agent.get("role_id"), "project_id": agent.get("project_id"),
                    "profile_path": str(profile_path), "profile": profile}
        finally:
            fcntl.flock(lock_fh, fcntl.LOCK_UN)


def _session_args(args):
    if args.conversation_id and args.session_id:
        raise _CodedError("Pass only one of --conversation-id and --session-id", "invalid_input")
    if args.conversation_id:
        return args.harness or "antigravity", args.conversation_id.strip()
    if args.session_id:
        return args.harness or "codex", args.session_id.strip()
    ag = os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "").strip()
    codex = os.environ.get("CODEX_THREAD_ID", "").strip()
    if args.harness in ("antigravity", "antigravity-remote"):
        return args.harness, ag
    if args.harness == "codex":
        return args.harness, codex
    if ag and codex:
        raise _CodedError("Both harness IDs are set, pass --harness explicitly", "invalid_input")
    return ("codex", codex) if codex else ("antigravity", ag)


def _is_configured_cli_runtime(cli_home: str, exe: str, gemini_dir: str, app_data_dir: str) -> bool:
    cli_home = os.path.abspath(os.path.expanduser(cli_home))

    def matches_home(value: str) -> bool:
        return not value or os.path.abspath(os.path.expanduser(value)) == cli_home

    if not matches_home(gemini_dir) or not matches_home(app_data_dir):
        return False
    expected_agentapi = os.path.abspath(os.path.join(cli_home, "bin", "agentapi"))
    if exe:
        actual_exe = os.path.abspath(os.path.expanduser(exe))
        if actual_exe == expected_agentapi:
            return True
        return (actual_exe == "/usr/local/bin/agy" and not gemini_dir
                and bool(app_data_dir) and matches_home(app_data_dir))
    return bool(gemini_dir and matches_home(gemini_dir))


def refresh_cli_runtime(harness: str, session_id: str, agents_dir: Path, roster_path: Path) -> Optional[str]:
    """Refresh Ovue only from this CLI session's own tool environment."""
    if harness != "antigravity":
        return None
    cli_home = os.environ.get("OVUE_CLI_HOME") or os.path.expanduser("~/.gemini/antigravity-cli")
    exe = os.environ.get("ANTIGRAVITY_AGENTAPI_EXE", "").strip()
    gemini_dir = os.environ.get("ANTIGRAVITY_GEMINI_DIR", "").strip()
    app_data_dir = os.environ.get("ANTIGRAVITY_APP_DATA_DIR", "").strip()
    if not _is_configured_cli_runtime(cli_home, exe, gemini_dir, app_data_dir):
        return None
    if os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "").strip().lower() != session_id.lower():
        return "different_session"
    helper = os.environ.get("OVUE_CLI_REGISTER_SCRIPT") or os.path.expanduser(
        "~/.gemini/config/sidecars/ovue/register_cli_runtime.py")
    if not os.path.isfile(helper):
        return "helper_not_installed"
    try:
        result = subprocess.run([sys.executable, helper, "--agents-dir", str(agents_dir),
                                 "--roster-path", str(roster_path), "--conversation-id", session_id],
                                capture_output=True, timeout=15, check=False)
        return "registered" if result.returncode == 0 else "registration_failed"
    except (OSError, subprocess.TimeoutExpired):
        return "registration_failed"


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Register or recover an identity in the shared roster.")
    parser.add_argument("--role", help="Role handle or ID, required for registration")
    parser.add_argument("--harness", choices=HARNESSES)
    parser.add_argument("--conversation-id", help="Antigravity or Antigravity remote conversation ID")
    parser.add_argument("--session-id", help="Codex thread UUID")
    parser.add_argument("--project-id", help="Project UUID or handle in projects_dir (overrides --workspace lookup)")
    parser.add_argument("--recover", action="store_true", help="Read the existing identity and profile")
    parser.add_argument("--idempotent", action="store_true",
                        help="Return the existing identity when the same session is already registered")
    parser.add_argument("--workspace", default=os.getcwd())
    parser.add_argument("--agents-dir", default=os.path.expanduser("~/.gemini/config/agents"))
    parser.add_argument("--projects-dir", default=os.path.expanduser("~/.gemini/config/projects"))
    parser.add_argument("--roster-path", help="Override roster JSON file path (default: <agents-dir>/roster.json)")
    parser.add_argument("--roles-path", help="Override roles JSON file path (default: <agents-dir>/roles.json)")
    args = parser.parse_args(argv)
    if not args.recover and not args.role:
        parser.error("--role is required for registration")
    try:
        harness, session_id = _session_args(args)
        roster_path = Path(args.roster_path) if args.roster_path else None
        roles_path = Path(args.roles_path) if args.roles_path else None
        if args.recover:
            result = recover_identity(harness, session_id, Path(args.agents_dir),
                                      roster_path=roster_path)
        else:
            result = register_me(args.role, session_id, Path(args.workspace),
                                 Path(args.agents_dir), Path(args.projects_dir),
                                 harness, project_id=args.project_id,
                                 idempotent=args.idempotent,
                                 roster_path=roster_path,
                                 roles_path=roles_path)
    except Exception as exc:
        error_code = getattr(exc, "error_code", "unavailable" if isinstance(exc, OSError) else "invalid_input")
        print(json.dumps({"ok": False, "error_code": error_code, "error": str(exc)}), file=sys.stderr)
        return 1
    runtime_status = refresh_cli_runtime(
        harness, session_id, Path(args.agents_dir), roster_path or Path(args.agents_dir) / "roster.json")
    if runtime_status is not None:
        result["ovue_cli_runtime"] = runtime_status
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
