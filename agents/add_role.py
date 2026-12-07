#!/usr/bin/env python3
"""Add a new role to roles.schema.json and roles.json.

Author: Ovie (Antigravity Agent) · Driver: Jonathan
"""

import argparse
import json
import os
from pathlib import Path
import re
import sys
from typing import Optional
import uuid

ROLE_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
DEFAULT_ROLE_DOC_BASE = "https://github.com/afroguy16/workbench/blob/main/roles"


def add_role(name: str, description: str, agents_dir: Path, role_doc: Optional[str] = None) -> dict:
    clean_name = name.strip().lstrip("@").lower()
    if not ROLE_NAME_RE.match(clean_name):
        raise ValueError(f"Invalid role name '{name}' (must match ^[a-z][a-z0-9-]{{0,31}}$)")
    clean_desc = description.strip()
    if not clean_desc:
        raise ValueError("description must be non-empty")
    clean_doc = (role_doc or f"{DEFAULT_ROLE_DOC_BASE}/{clean_name}.md").strip()
    if not clean_doc:
        raise ValueError("role_doc must be non-empty")

    schema_path = agents_dir / "roles.schema.json"
    roles_path = agents_dir / "roles.json"

    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    enum_list = schema["properties"]["roles"]["items"]["properties"]["name"]["enum"]
    if clean_name not in enum_list:
        enum_list.append(clean_name)
        schema_path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")

    roles_data = json.loads(roles_path.read_text(encoding="utf-8")) if roles_path.is_file() else {"roles": []}
    for existing in roles_data.get("roles", []):
        if existing.get("name", "").lower() == clean_name:
            raise ValueError(f"Role '{clean_name}' already exists in {roles_path}")

    role_id = str(uuid.uuid4())
    roles_data.setdefault("roles", []).append({
        "id": role_id,
        "name": clean_name,
        "description": clean_desc,
        "role_doc": clean_doc,
    })
    roles_path.write_text(json.dumps(roles_data, indent=2) + "\n", encoding="utf-8")

    return {"ok": True, "id": role_id, "name": clean_name, "description": clean_desc, "role_doc": clean_doc}


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Add a new role to roles.schema.json and roles.json.")
    parser.add_argument("--name", required=True, help="Short role name (e.g. design, qa)")
    parser.add_argument("--description", required=True, help="Role definition")
    parser.add_argument("--role-doc", default=None, help="URL to the role doc (defaults to workbench roles/<name>.md)")
    parser.add_argument("--agents-dir", default=os.path.expanduser("~/.gemini/config/agents"))
    args = parser.parse_args(argv)

    try:
        result = add_role(args.name, args.description, Path(args.agents_dir), role_doc=args.role_doc)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
