#!/usr/bin/env python3
"""Claim an agent name, create a profile, and register in roster.json.

Author: Ovie (Antigravity Agent) · Driver: Jonathan
"""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import sys
from typing import Optional, Tuple

ROW_RE = re.compile(
    r"^\|\s*(\d+)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*Not Taken\s*\|\s*[^|]*\|\s*$"
)
DEFAULT_POLICIES_URL = (
    "https://raw.githubusercontent.com/afroguy16/workbench/main/skills/workbench-policies/SKILL.md"
)


def _resolve_role(raw_role: str, roles_path: Path) -> Tuple[str, str, str]:
    data = json.loads(roles_path.read_text(encoding="utf-8"))
    key = raw_role.strip().lstrip("@").lower()
    for role in data.get("roles", []):
        if role.get("name", "").lower() == key or role.get("id", "").lower() == key:
            role_doc = (role.get("role_doc") or "").strip()
            if not role_doc:
                raise ValueError(f"Role '{role['name']}' in {roles_path} is missing required 'role_doc'")
            return role["id"], role["name"], role_doc
    raise ValueError(f"Unknown role '{raw_role}' in {roles_path}")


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
    raise ValueError(f"No project in {projects_dir} matches workspace '{workspace}'")


def _claim_name(names_path: Path, role_name: str) -> str:
    lines = names_path.read_text(encoding="utf-8").splitlines(keepends=True)
    for idx, line in enumerate(lines):
        match = ROW_RE.match(line.strip("\r\n"))
        if match:
            num, name, region = match.group(1), match.group(2).strip(), match.group(3).strip()
            lines[idx] = f"| {num} | {name} | {region} | Taken | {role_name} |\n"
            names_path.write_text("".join(lines), encoding="utf-8")
            return name
    raise RuntimeError(f"No 'Not Taken' names left in {names_path}")


def register_me(
    role: str,
    conversation_id: str,
    workspace: Path,
    agents_dir: Path,
    projects_dir: Path,
) -> dict:
    if not conversation_id:
        raise ValueError("conversation_id is required (pass --conversation-id or set ANTIGRAVITY_CONVERSATION_ID)")

    roles_path = agents_dir / "roles.json"
    names_path = agents_dir / "agent_names.md"
    roster_path = agents_dir / "roster.json"
    lock_path = agents_dir / ".register_me.lock"
    agents_dir.mkdir(parents=True, exist_ok=True)

    with open(lock_path, "w", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh, fcntl.LOCK_EX)
        try:
            role_id, role_name, role_doc = _resolve_role(role, roles_path)
            project_id, project_name = _resolve_project(workspace, projects_dir)
            name = _claim_name(names_path, role_name)

            profile_dir = agents_dir / "profiles"
            profile_dir.mkdir(parents=True, exist_ok=True)
            profile_path = profile_dir / f"{name.lower()}.json"
            profile = {
                "name": name,
                "role": f"@{role_name}",
                "project": f"@{project_name}",
                "role_doc": role_doc,
                "policies": DEFAULT_POLICIES_URL,
                "roster_dir": str(agents_dir),
            }
            profile_path.write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")

            roster = json.loads(roster_path.read_text(encoding="utf-8"))
            roster.setdefault("agents", []).append({
                "name": name,
                "conversation_id": conversation_id,
                "role_id": role_id,
                "project_id": project_id,
            })
            roster_path.write_text(json.dumps(roster, indent=2) + "\n", encoding="utf-8")
        finally:
            fcntl.flock(lock_fh, fcntl.LOCK_UN)

    return {
        "ok": True,
        "name": name,
        "role": f"@{role_name}",
        "role_id": role_id,
        "project": f"@{project_name}",
        "project_id": project_id,
        "conversation_id": conversation_id,
        "profile_path": str(profile_path),
        "role_doc": role_doc,
        "policies": DEFAULT_POLICIES_URL,
    }


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Claim an agent name, create profile, and register in roster.json.")
    parser.add_argument("--role", required=True, help="Role handle or ID (e.g. @dev, po)")
    parser.add_argument("--conversation-id", default=os.environ.get("ANTIGRAVITY_CONVERSATION_ID", ""))
    parser.add_argument("--workspace", default=os.getcwd())
    parser.add_argument("--agents-dir", default=os.path.expanduser("~/.gemini/config/agents"))
    parser.add_argument("--projects-dir", default=os.path.expanduser("~/.gemini/config/projects"))
    args = parser.parse_args(argv)

    try:
        result = register_me(
            role=args.role,
            conversation_id=args.conversation_id.strip(),
            workspace=Path(args.workspace),
            agents_dir=Path(args.agents_dir),
            projects_dir=Path(args.projects_dir),
        )
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
