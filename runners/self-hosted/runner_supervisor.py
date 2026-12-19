#!/usr/bin/env python3
"""Host-side JIT supervisor for disposable, isolated GitHub Actions runners.

Author: Dapo (Antigravity Agent) · Driver: Jonathan
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

REPO_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
LABEL_RE = re.compile(r"^[A-Za-z0-9._-]+$")
SIZE_RE = re.compile(r"^[1-9][0-9]*[kmgKMG]$")
DOCKER_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")
RUNNER_UID_GID = "10001:10001"
EPHEMERAL_VOLUME_LABEL = "workbench.runner.ephemeral=1"


@dataclass(frozen=True)
class RunnerConfig:
    repo_owner: str
    repo_name: str
    runner_name_prefix: str
    runner_labels: tuple[str, ...]
    runner_arch: str
    runner_image: str
    runner_network: str
    runner_subnet: str
    cpu_limit: str
    memory_limit: str
    memory_swap_limit: str
    pids_limit: int
    tmpfs_tmp_size: str
    tmpfs_home_size: str
    disk_check_path: str
    min_free_disk_mib: int
    job_timeout_seconds: int
    poll_backoff_seconds: int
    error_backoff_seconds: int
    github_token_file: str
    strict_token_perms: bool
    runner_group_id: int

    @property
    def repository(self) -> str:
        return f"{self.repo_owner}/{self.repo_name}"


def parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"Invalid env line (missing '='): {line}")
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        values[key] = val
    return values


def _require_str(env: Mapping[str, str], key: str, default: str | None = None) -> str:
    value = env.get(key, default if default is not None else "").strip()
    if not value:
        raise ValueError(f"Missing required setting: {key}")
    return value


def _parse_int(env: Mapping[str, str], key: str, default: int, *, minimum: int, maximum: int) -> int:
    raw = env.get(key, str(default)).strip()
    try:
        parsed = int(raw)
    except ValueError as exc:
        raise ValueError(f"{key} must be an integer, got {raw!r}") from exc
    if parsed < minimum or parsed > maximum:
        raise ValueError(f"{key} must be between {minimum} and {maximum}, got {parsed}")
    return parsed


def _parse_float(raw: str, key: str, *, minimum: float, maximum: float) -> float:
    try:
        parsed = float(raw)
    except ValueError as exc:
        raise ValueError(f"{key} must be numeric, got {raw!r}") from exc
    if parsed < minimum or parsed > maximum:
        raise ValueError(f"{key} must be between {minimum} and {maximum}, got {parsed}")
    return parsed


def _parse_size_mib(raw: str, key: str) -> int:
    if not SIZE_RE.match(raw):
        raise ValueError(f"{key} must match <int>[k|m|g], got {raw!r}")
    amount = int(raw[:-1])
    unit = raw[-1].lower()
    if unit == "k":
        return max(1, amount // 1024)
    if unit == "m":
        return amount
    return amount * 1024


def validate_config(env: Mapping[str, str]) -> RunnerConfig:
    repo_owner = _require_str(env, "REPO_OWNER")
    repo_name = _require_str(env, "REPO_NAME")
    if not REPO_SEGMENT_RE.match(repo_owner):
        raise ValueError(f"Invalid REPO_OWNER: {repo_owner!r}")
    if not REPO_SEGMENT_RE.match(repo_name):
        raise ValueError(f"Invalid REPO_NAME: {repo_name!r}")

    prefix = _require_str(env, "RUNNER_NAME_PREFIX", "isolated-runner")
    if not DOCKER_NAME_RE.match(prefix):
        raise ValueError(f"Invalid RUNNER_NAME_PREFIX: {prefix!r}")

    labels_raw = _require_str(env, "RUNNER_LABELS")
    labels = tuple(item.strip() for item in labels_raw.split(",") if item.strip())
    if not labels:
        raise ValueError("RUNNER_LABELS must contain at least one label")
    for label in labels:
        if not LABEL_RE.match(label):
            raise ValueError(f"Invalid runner label: {label!r}")

    runner_arch = _require_str(env, "RUNNER_ARCH", "arm64")
    if runner_arch not in {"arm64", "x64"}:
        raise ValueError(f"RUNNER_ARCH must be 'arm64' or 'x64', got {runner_arch!r}")

    runner_image = _require_str(env, "RUNNER_IMAGE", "workbench-gha-runner:latest")
    runner_network = _require_str(env, "RUNNER_NETWORK", "gha_runner_net")
    if not DOCKER_NAME_RE.match(runner_network) or runner_network in {"host", "bridge", "none"}:
        raise ValueError(f"RUNNER_NETWORK must be a dedicated bridge network, got {runner_network!r}")
    runner_subnet = _require_str(env, "RUNNER_SUBNET", "172.30.0.0/24")

    cpu_limit = _require_str(env, "CPU_LIMIT", "1.0")
    _parse_float(cpu_limit, "CPU_LIMIT", minimum=0.25, maximum=8.0)

    memory_limit = _require_str(env, "MEMORY_LIMIT", "1280m")
    memory_swap_limit = _require_str(env, "MEMORY_SWAP_LIMIT", "1536m")
    mem_mib = _parse_size_mib(memory_limit, "MEMORY_LIMIT")
    swap_mib = _parse_size_mib(memory_swap_limit, "MEMORY_SWAP_LIMIT")
    if mem_mib < 256:
        raise ValueError(f"MEMORY_LIMIT must be at least 256m, got {memory_limit!r}")
    if swap_mib < mem_mib:
        raise ValueError("MEMORY_SWAP_LIMIT must be greater than or equal to MEMORY_LIMIT")

    pids_limit = _parse_int(env, "PIDS_LIMIT", 256, minimum=64, maximum=2048)

    tmpfs_tmp_size = _require_str(env, "TMPFS_TMP_SIZE", "128m")
    tmpfs_home_size = _require_str(env, "TMPFS_HOME_SIZE", "64m")
    _parse_size_mib(tmpfs_tmp_size, "TMPFS_TMP_SIZE")
    _parse_size_mib(tmpfs_home_size, "TMPFS_HOME_SIZE")

    disk_check_path = _require_str(env, "DISK_CHECK_PATH", "/")
    min_free_disk_mib = _parse_int(env, "MIN_FREE_DISK_MIB", 3072, minimum=512, maximum=1048576)
    job_timeout_seconds = _parse_int(env, "JOB_TIMEOUT_SECONDS", 1800, minimum=60, maximum=21600)
    poll_backoff_seconds = _parse_int(env, "POLL_BACKOFF_SECONDS", 5, minimum=1, maximum=300)
    error_backoff_seconds = _parse_int(env, "ERROR_BACKOFF_SECONDS", 30, minimum=5, maximum=600)

    github_token_file = _require_str(env, "GITHUB_TOKEN_FILE")
    strict_token_perms = env.get("STRICT_TOKEN_PERMS", "1").strip() != "0"
    runner_group_id = _parse_int(env, "RUNNER_GROUP_ID", 1, minimum=1, maximum=1000000)

    return RunnerConfig(
        repo_owner=repo_owner,
        repo_name=repo_name,
        runner_name_prefix=prefix,
        runner_labels=labels,
        runner_arch=runner_arch,
        runner_image=runner_image,
        runner_network=runner_network,
        runner_subnet=runner_subnet,
        cpu_limit=cpu_limit,
        memory_limit=memory_limit,
        memory_swap_limit=memory_swap_limit,
        pids_limit=pids_limit,
        tmpfs_tmp_size=tmpfs_tmp_size,
        tmpfs_home_size=tmpfs_home_size,
        disk_check_path=disk_check_path,
        min_free_disk_mib=min_free_disk_mib,
        job_timeout_seconds=job_timeout_seconds,
        poll_backoff_seconds=poll_backoff_seconds,
        error_backoff_seconds=error_backoff_seconds,
        github_token_file=github_token_file,
        strict_token_perms=strict_token_perms,
        runner_group_id=runner_group_id,
    )


def check_disk_headroom(path: str, min_free_mib: int) -> tuple[bool, int]:
    usage = shutil.disk_usage(path)
    free_mib = usage.free // (1024 * 1024)
    return free_mib >= min_free_mib, free_mib


def read_token(token_file: str, *, strict_perms: bool) -> str:
    path = Path(token_file)
    if not path.is_file():
        raise FileNotFoundError(f"GitHub token file not found: {token_file}")
    if strict_perms:
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise PermissionError(
                f"GitHub token file {token_file} must not be group- or world-accessible (mode {oct(mode)})"
            )
    token = path.read_text(encoding="utf-8").strip()
    if not token:
        raise ValueError(f"GitHub token file is empty: {token_file}")
    return token


def build_jit_labels(config: RunnerConfig) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for label in ("self-hosted", "linux", config.runner_arch, *config.runner_labels):
        key = label.lower()
        if key not in seen:
            seen.add(key)
            ordered.append(label)
    return ordered


def generate_jit_config(config: RunnerConfig, runner_name: str, token: str) -> tuple[str, int | None]:
    url = f"https://api.github.com/repos/{config.repo_owner}/{config.repo_name}/actions/runners/generate-jitconfig"
    payload = json.dumps(
        {
            "name": runner_name,
            "runner_group_id": config.runner_group_id,
            "labels": build_jit_labels(config),
            "work_folder": "_work",
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "workbench-isolated-runner-supervisor",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"GitHub JIT config API failed with HTTP {exc.code}: {detail}") from exc

    encoded = body.get("encoded_jit_config", "")
    if not encoded:
        raise RuntimeError("GitHub JIT config response omitted encoded_jit_config")
    runner_obj = body.get("runner")
    runner_id = int(runner_obj["id"]) if isinstance(runner_obj, dict) and runner_obj.get("id") is not None else None
    return str(encoded), runner_id


def delete_runner(config: RunnerConfig, runner_id: int, token: str) -> None:
    url = f"https://api.github.com/repos/{config.repo_owner}/{config.repo_name}/actions/runners/{runner_id}"
    req = urllib.request.Request(
        url,
        method="DELETE",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "workbench-isolated-runner-supervisor",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15):
            pass
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            _log("runner_deregister_warning", repository=config.repository, runner_id=runner_id, http_status=exc.code)
    except Exception as exc:
        _log("runner_deregister_warning", repository=config.repository, runner_id=runner_id, error=str(exc))


def build_docker_run_cmd(
    config: RunnerConfig,
    *,
    container_name: str,
    work_volume_name: str,
) -> list[str]:
    return [
        "docker",
        "run",
        "--rm",
        "--init",
        "--name",
        container_name,
        "--hostname",
        container_name,
        "--read-only",
        "--user",
        RUNNER_UID_GID,
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        "--network",
        config.runner_network,
        "--cpus",
        config.cpu_limit,
        "--memory",
        config.memory_limit,
        "--memory-swap",
        config.memory_swap_limit,
        "--pids-limit",
        str(config.pids_limit),
        "--tmpfs",
        f"/tmp:rw,nosuid,nodev,size={config.tmpfs_tmp_size}",
        "--tmpfs",
        f"/home/runner:rw,nosuid,nodev,uid=10001,gid=10001,size={config.tmpfs_home_size}",
        "--mount",
        f"type=volume,src={work_volume_name},dst=/runner",
        "--label",
        f"workbench.runner.repo={config.repository}",
        "--label",
        "workbench.runner.isolated=1",
        "-e",
        "ENCODED_JIT_CONFIG",
        config.runner_image,
    ]


def _log(event: str, **fields: object) -> None:
    record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "event": event, **fields}
    print(json.dumps(record, sort_keys=True), flush=True)


def _cleanup_ephemeral_volumes(repo: str) -> None:
    proc = subprocess.run(
        [
            "docker",
            "volume",
            "ls",
            "-q",
            "--filter",
            f"label={EPHEMERAL_VOLUME_LABEL}",
            "--filter",
            f"label=workbench.runner.repo={repo}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    for vol in proc.stdout.splitlines():
        vol_name = vol.strip()
        if vol_name:
            subprocess.run(["docker", "volume", "rm", "-f", vol_name], capture_output=True, check=False)


def run_single_slot(config: RunnerConfig, stop_event: threading.Event | None = None) -> int:
    ok, free_mib = check_disk_headroom(config.disk_check_path, config.min_free_disk_mib)
    if not ok:
        _log(
            "disk_circuit_breaker_open",
            repository=config.repository,
            free_mib=free_mib,
            min_free_disk_mib=config.min_free_disk_mib,
        )
        return 75

    suffix = secrets.token_hex(4)
    runner_name = f"{config.runner_name_prefix}-{suffix}"
    container_name = f"gha-{config.repo_name}-{suffix}"
    work_volume_name = f"gha-work-{config.repo_name}-{suffix}"

    token = read_token(config.github_token_file, strict_perms=config.strict_token_perms)
    encoded_jit, runner_id = generate_jit_config(config, runner_name, token)

    subprocess.run(
        [
            "docker",
            "volume",
            "create",
            "--label",
            EPHEMERAL_VOLUME_LABEL,
            "--label",
            f"workbench.runner.repo={config.repository}",
            work_volume_name,
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    cmd = build_docker_run_cmd(config, container_name=container_name, work_volume_name=work_volume_name)
    child_env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "ENCODED_JIT_CONFIG": encoded_jit}
    _log(
        "runner_slot_starting",
        repository=config.repository,
        runner_name=runner_name,
        container_name=container_name,
        free_mib=free_mib,
    )

    started = time.monotonic()
    exit_code = 1
    proc = subprocess.Popen(cmd, env=child_env)
    try:
        while True:
            ret = proc.poll()
            if ret is not None:
                exit_code = ret
                break
            if stop_event is not None and stop_event.is_set():
                subprocess.run(["docker", "stop", "-t", "10", container_name], capture_output=True, check=False)
                try:
                    exit_code = proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    exit_code = 143
                break
            if (time.monotonic() - started) > config.job_timeout_seconds:
                _log("runner_slot_timeout", container_name=container_name, timeout_seconds=config.job_timeout_seconds)
                subprocess.run(["docker", "rm", "-f", container_name], capture_output=True, check=False)
                proc.kill()
                exit_code = 124
                break
            time.sleep(0.5)
    finally:
        subprocess.run(["docker", "rm", "-f", container_name], capture_output=True, check=False)
        subprocess.run(["docker", "volume", "rm", "-f", work_volume_name], capture_output=True, check=False)
        if runner_id is not None and (exit_code != 0 or (stop_event is not None and stop_event.is_set())):
            delete_runner(config, runner_id, token)
        elapsed = round(time.monotonic() - started, 2)
        _log(
            "runner_slot_finished",
            repository=config.repository,
            runner_name=runner_name,
            container_name=container_name,
            exit_code=exit_code,
            elapsed_seconds=elapsed,
        )

    return exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Supervise one isolated ephemeral GitHub Actions runner slot.")
    parser.add_argument("--env-file", required=True, help="Path to runner configuration .env file")
    parser.add_argument("--check-config", action="store_true", help="Validate config and print sanitized JSON summary")
    parser.add_argument("--once", action="store_true", help="Run a single ephemeral slot and exit")
    args = parser.parse_args(argv)

    env = parse_env_file(Path(args.env_file))
    config = validate_config(env)

    if args.check_config:
        ok, free_mib = check_disk_headroom(config.disk_check_path, config.min_free_disk_mib)
        summary = {
            "status": "ok",
            "repository": config.repository,
            "runner_labels": list(config.runner_labels),
            "runner_arch": config.runner_arch,
            "runner_network": config.runner_network,
            "cpu_limit": config.cpu_limit,
            "memory_limit": config.memory_limit,
            "memory_swap_limit": config.memory_swap_limit,
            "pids_limit": config.pids_limit,
            "disk_headroom_ok": ok,
            "free_mib": free_mib,
            "min_free_disk_mib": config.min_free_disk_mib,
        }
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 0

    stop_event = threading.Event()

    def _handle_stop(signum: int, _frame: object) -> None:
        stop_event.set()
        _log("supervisor_stop_requested", signal=signum)

    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)

    _cleanup_ephemeral_volumes(config.repository)

    if args.once:
        return run_single_slot(config, stop_event=stop_event)

    while not stop_event.is_set():
        try:
            code = run_single_slot(config, stop_event=stop_event)
            sleep_for = config.poll_backoff_seconds if code == 0 else config.error_backoff_seconds
        except Exception as exc:
            _log("runner_slot_error", repository=config.repository, error=str(exc))
            sleep_for = config.error_backoff_seconds
        if not stop_event.is_set():
            stop_event.wait(sleep_for)

    _cleanup_ephemeral_volumes(config.repository)
    return 0


if __name__ == "__main__":
    sys.exit(main())
