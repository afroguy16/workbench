#!/usr/bin/env python3
"""Deterministic JSON health check for an isolated self-hosted runner slot.

Author: Dapo (Antigravity Agent) · Driver: Jonathan
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from runner_supervisor import check_disk_headroom, parse_env_file, read_token, validate_config


def query_docker_containers(repo: str) -> list[dict[str, str]]:
    proc = subprocess.run(
        [
            "docker",
            "ps",
            "--filter",
            f"label=workbench.runner.repo={repo}",
            "--format",
            "{{.Names}}\t{{.Status}}\t{{.Image}}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return []
    rows: list[dict[str, str]] = []
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            rows.append({"name": parts[0], "status": parts[1], "image": parts[2]})
    return rows


def query_systemd_state(service_name: str) -> str:
    proc = subprocess.run(
        ["systemctl", "is-active", service_name],
        capture_output=True,
        text=True,
        check=False,
    )
    return (proc.stdout or proc.stderr).strip() or "unknown"


def query_github_runners(repo_owner: str, repo_name: str, token: str) -> dict[str, object]:
    url = f"https://api.github.com/repos/{repo_owner}/{repo_name}/actions/runners"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "workbench-isolated-runner-healthcheck",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return {"ok": False, "http_status": exc.code}
    runners = [
        {
            "name": r.get("name"),
            "status": r.get("status"),
            "busy": bool(r.get("busy")),
            "labels": [lbl.get("name") for lbl in r.get("labels", []) if isinstance(lbl, dict)],
        }
        for r in data.get("runners", [])
    ]
    online_count = sum(1 for r in runners if r.get("status") == "online")
    return {
        "ok": True,
        "total_count": int(data.get("total_count", len(runners))),
        "online_count": online_count,
        "runners": runners,
    }


def evaluate_health(
    *,
    repository: str,
    disk_ok: bool,
    free_mib: int,
    min_free_disk_mib: int,
    containers: list[dict[str, str]],
    systemd_state: str | None = None,
    github_state: dict[str, object] | None = None,
) -> dict[str, object]:
    healthy = disk_ok and len(containers) <= 1
    if systemd_state is not None:
        healthy = healthy and systemd_state == "active"
    if github_state is not None:
        healthy = healthy and bool(github_state.get("ok")) and int(github_state.get("online_count", 0)) >= 1

    result: dict[str, object] = {
        "status": "healthy" if healthy else "degraded",
        "repository": repository,
        "disk": {
            "ok": disk_ok,
            "free_mib": free_mib,
            "min_free_disk_mib": min_free_disk_mib,
        },
        "active_containers": containers,
        "concurrency_within_limit": len(containers) <= 1,
    }
    if systemd_state is not None:
        result["systemd_state"] = systemd_state
    if github_state is not None:
        result["github_runners"] = github_state
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check health of an isolated self-hosted Actions runner slot.")
    parser.add_argument("--env-file", required=True, help="Path to runner configuration .env file")
    parser.add_argument("--service", help="Optional systemd unit name to inspect")
    parser.add_argument("--check-github", action="store_true", help="Also query GitHub repository runners API")
    args = parser.parse_args(argv)

    config = validate_config(parse_env_file(Path(args.env_file)))
    disk_ok, free_mib = check_disk_headroom(config.disk_check_path, config.min_free_disk_mib)
    containers = query_docker_containers(config.repository)
    systemd_state = query_systemd_state(args.service) if args.service else None

    github_state = None
    if args.check_github:
        token = read_token(config.github_token_file, strict_perms=config.strict_token_perms)
        github_state = query_github_runners(config.repo_owner, config.repo_name, token)

    report = evaluate_health(
        repository=config.repository,
        disk_ok=disk_ok,
        free_mib=free_mib,
        min_free_disk_mib=config.min_free_disk_mib,
        containers=containers,
        systemd_state=systemd_state,
        github_state=github_state,
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "healthy" else 1


if __name__ == "__main__":
    sys.exit(main())
