#!/usr/bin/env python3
"""Compare or install Workbench's shared issue and Project workflow files."""

import argparse
import json
import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VARIABLES = {
    "ticket_prefix": "WORKBENCH_TICKET_PREFIX",
    "board_owner": "WORKBENCH_BOARD_OWNER",
    "board_owner_type": "WORKBENCH_BOARD_OWNER_TYPE",
    "board_number": "WORKBENCH_BOARD_NUMBER",
    "backlog": "WORKBENCH_BOARD_BACKLOG",
    "ready": "WORKBENCH_BOARD_READY",
    "in_progress": "WORKBENCH_BOARD_IN_PROGRESS",
    "in_review": "WORKBENCH_BOARD_IN_REVIEW",
    "done": "WORKBENCH_BOARD_DONE",
    "intake_label": "WORKBENCH_BOARD_INTAKE_LABEL",
}
FILES = {
    "assets/workflows/board-issue.yml": ".github/workflows/board-issue.yml",
    "assets/workflows/board-status.yml": ".github/workflows/board-status.yml",
    "assets/workflows/board-taken.yml": ".github/workflows/board-taken.yml",
    "assets/workflows/ticket-number.yml": ".github/workflows/ticket-number.yml",
    "assets/ISSUE_TEMPLATE/ticket.yml": ".github/ISSUE_TEMPLATE/ticket.yml",
    "assets/ISSUE_TEMPLATE/config.yml": ".github/ISSUE_TEMPLATE/config.yml",
    "assets/pull_request_template.md": ".github/pull_request_template.md",
}


def load_config(path):
    data = json.loads(path.read_text())
    missing = VARIABLES.keys() - {"intake_label"} - data.keys()
    if missing:
        raise ValueError(f"missing configuration: {', '.join(sorted(missing))}")
    if not isinstance(data["ticket_prefix"], str) or not re.fullmatch(r"[A-Z][A-Z0-9]*", data["ticket_prefix"]):
        raise ValueError("ticket_prefix must be uppercase letters or digits, starting with a letter")
    if data["board_owner_type"] not in ("user", "organization"):
        raise ValueError("board_owner_type must be user or organization")
    if type(data["board_number"]) is not int or data["board_number"] < 1:
        raise ValueError("board_number must be a positive integer")
    for key in VARIABLES.keys() - {"ticket_prefix", "board_number", "intake_label"}:
        if not isinstance(data[key], str) or not data[key].strip():
            raise ValueError(f"{key} must be a nonempty string")
    if not isinstance(data.get("intake_label", ""), str):
        raise ValueError("intake_label must be a string")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, help="local checkout of the target repository")
    parser.add_argument("--config", type=Path, required=True, help="JSON with ticket and Project values")
    parser.add_argument("--apply", action="store_true", help="copy missing files")
    parser.add_argument("--set-variables", action="store_true", help="set GitHub repository variables using gh")
    args = parser.parse_args()
    repo = args.repo.resolve()
    if not (repo / ".git").exists():
        parser.error("target must be a Git checkout")
    config = load_config(args.config)
    for source_name, target_name in FILES.items():
        source = ROOT / source_name
        target = repo / target_name
        content = source.read_text()
        if "{{TICKET_PREFIX}}" in content:
            content = content.replace("{{TICKET_PREFIX}}", config["ticket_prefix"])
        if target.exists():
            state = "current" if target.read_text() == content else "review existing"
        elif args.apply:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
            state = "added"
        else:
            state = "missing"
        print(f"{target_name}: {state}")
    if args.set_variables:
        result = subprocess.run(["git", "-C", str(repo), "remote", "get-url", "origin"], capture_output=True, text=True, check=True)
        remote = result.stdout.strip()
        match = re.fullmatch(r"(?:https://github.com/|git@github.com:)([^/]+/[^/]+?)(?:\.git)?", remote)
        if not match:
            parser.error("origin must be a github.com repository")
        for key, name in VARIABLES.items():
            if key == "intake_label" and not config.get(key):
                result = subprocess.run(
                    ["gh", "variable", "list", "--repo", match.group(1), "--json", "name", "--jq", ".[].name"],
                    capture_output=True, text=True, check=True,
                )
                if name in result.stdout.splitlines():
                    subprocess.run(["gh", "variable", "delete", name, "--repo", match.group(1)], check=True)
                print(f"{name}: unset (all new issues eligible)")
                continue
            subprocess.run(["gh", "variable", "set", name, "--repo", match.group(1), "--body", str(config[key])], check=True)
            print(f"{name}: set")


if __name__ == "__main__":
    main()
