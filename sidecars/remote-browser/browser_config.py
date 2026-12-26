#!/usr/bin/env python3
"""Configuration validator and private CDP attach verifier for the persistent remote browser kit (#103).

Author: Tari (Antigravity Agent) · Driver: Jonathan
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
from typing import Any, Callable, Dict, List, Optional, Tuple
import urllib.error
import urllib.parse
import urllib.request

_SIZE_RE = re.compile(r"^(\d+(?:\.\d+)?)([kmgKMG]?)$")
_FORBIDDEN_BIND_HOSTS = {"0.0.0.0", "::", "*"}
_FORBIDDEN_NETWORKS = {"host", "bridge", "none"}


def parse_env_file(path: Path) -> Dict[str, str]:
    values: Dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"Invalid env line in {path}: {raw}")
        key, val = line.split("=", 1)
        values[key.strip()] = val.strip().strip('"').strip("'")
    return values


def parse_size_bytes(raw: str) -> int:
    m = _SIZE_RE.match(raw.strip())
    if not m:
        raise ValueError(f"Invalid byte size: {raw}")
    num = float(m.group(1))
    unit = m.group(2).lower()
    scale = {"": 1, "k": 1024, "m": 1024**2, "g": 1024**3}[unit]
    return int(num * scale)


def is_private_or_loopback_host(host: str) -> bool:
    clean = host.strip().lower()
    if clean in _FORBIDDEN_BIND_HOSTS or not clean:
        return False
    if clean == "localhost":
        return True
    try:
        addr = ipaddress.ip_address(clean)
        return addr.is_loopback or addr.is_private
    except ValueError:
        return False


@dataclass(frozen=True)
class RemoteBrowserConfig:
    container_name: str
    profile_volume: str
    profile_dir: str
    cdp_bind_host: str
    cdp_port: int
    novnc_bind_host: str
    novnc_port: int
    network: str
    vnc_password_file: str
    strict_secret_perms: bool
    cpu_limit: float
    memory_limit: str
    memory_swap_limit: str
    shm_size: str
    pids_limit: int
    min_free_disk_mib: int


def validate_config(env: Dict[str, str]) -> RemoteBrowserConfig:
    required = (
        "BROWSER_CONTAINER_NAME",
        "BROWSER_PROFILE_VOLUME",
        "BROWSER_PROFILE_DIR",
        "CDP_BIND_HOST",
        "CDP_PORT",
        "NOVNC_BIND_HOST",
        "NOVNC_PORT",
        "BROWSER_NETWORK",
        "VNC_PASSWORD_FILE",
        "CPU_LIMIT",
        "MEMORY_LIMIT",
        "MEMORY_SWAP_LIMIT",
        "SHM_SIZE",
        "PIDS_LIMIT",
        "MIN_FREE_DISK_MIB",
    )
    missing = [k for k in required if not env.get(k, "").strip()]
    if missing:
        raise ValueError(f"Missing required remote browser settings: {', '.join(missing)}")

    cdp_host = env["CDP_BIND_HOST"].strip()
    novnc_host = env["NOVNC_BIND_HOST"].strip()
    if not is_private_or_loopback_host(cdp_host):
        raise ValueError(f"CDP_BIND_HOST must be loopback or RFC1918 private, got {cdp_host!r}")
    if not is_private_or_loopback_host(novnc_host):
        raise ValueError(f"NOVNC_BIND_HOST must be loopback or RFC1918 private, got {novnc_host!r}")

    cdp_port = int(env["CDP_PORT"])
    novnc_port = int(env["NOVNC_PORT"])
    if not (1 <= cdp_port <= 65535) or not (1 <= novnc_port <= 65535):
        raise ValueError("CDP_PORT and NOVNC_PORT must be valid TCP ports (1..65535)")
    if cdp_port == novnc_port:
        raise ValueError("CDP_PORT and NOVNC_PORT must be distinct")

    network = env["BROWSER_NETWORK"].strip()
    if network.lower() in _FORBIDDEN_NETWORKS:
        raise ValueError(f"BROWSER_NETWORK cannot be {network!r}; use a dedicated isolated bridge")

    cpu_limit = float(env["CPU_LIMIT"])
    if cpu_limit <= 0:
        raise ValueError("CPU_LIMIT must be > 0")

    mem_bytes = parse_size_bytes(env["MEMORY_LIMIT"])
    swap_bytes = parse_size_bytes(env["MEMORY_SWAP_LIMIT"])
    shm_bytes = parse_size_bytes(env["SHM_SIZE"])
    if swap_bytes < mem_bytes:
        raise ValueError("MEMORY_SWAP_LIMIT must be >= MEMORY_LIMIT")
    if shm_bytes < 64 * 1024 * 1024:
        raise ValueError("SHM_SIZE must be at least 64m for Chromium stability")

    pids_limit = int(env["PIDS_LIMIT"])
    if pids_limit < 64:
        raise ValueError("PIDS_LIMIT must be >= 64")

    min_disk = int(env["MIN_FREE_DISK_MIB"])
    if min_disk < 512:
        raise ValueError("MIN_FREE_DISK_MIB must be >= 512")

    strict_perms = env.get("STRICT_SECRET_PERMS", "1").strip() != "0"
    pw_file = env["VNC_PASSWORD_FILE"].strip()
    if strict_perms:
        pw_path = Path(pw_file)
        if not pw_path.exists():
            raise ValueError(f"VNC_PASSWORD_FILE does not exist: {pw_file}")
        mode = stat.S_IMODE(pw_path.stat().st_mode)
        if mode & 0o077:
            raise ValueError(f"VNC_PASSWORD_FILE {pw_file} must not be group/world accessible (got {oct(mode)})")
        if pw_path.stat().st_size == 0:
            raise ValueError(f"VNC_PASSWORD_FILE {pw_file} is empty")

    return RemoteBrowserConfig(
        container_name=env["BROWSER_CONTAINER_NAME"].strip(),
        profile_volume=env["BROWSER_PROFILE_VOLUME"].strip(),
        profile_dir=env["BROWSER_PROFILE_DIR"].strip(),
        cdp_bind_host=cdp_host,
        cdp_port=cdp_port,
        novnc_bind_host=novnc_host,
        novnc_port=novnc_port,
        network=network,
        vnc_password_file=pw_file,
        strict_secret_perms=strict_perms,
        cpu_limit=cpu_limit,
        memory_limit=env["MEMORY_LIMIT"].strip(),
        memory_swap_limit=env["MEMORY_SWAP_LIMIT"].strip(),
        shm_size=env["SHM_SIZE"].strip(),
        pids_limit=pids_limit,
        min_free_disk_mib=min_disk,
    )


def _default_http_get(url: str) -> Tuple[int, Any]:
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise RuntimeError(f"CDP request failed: {exc.reason}") from exc


def verify_cdp_endpoint(
    cdp_base_url: str,
    *,
    http_get: Optional[Callable[[str], Tuple[int, Any]]] = None,
) -> Dict[str, Any]:
    """Verify a private/loopback CDP endpoint is reachable and list open page targets."""
    parsed = urllib.parse.urlparse(cdp_base_url)
    host = parsed.hostname or ""
    if not is_private_or_loopback_host(host):
        raise ValueError(f"Refusing to attach to non-private CDP host: {host!r}")

    fetch = http_get or _default_http_get
    base = cdp_base_url.rstrip("/")
    v_status, version_data = fetch(f"{base}/json/version")
    if v_status != 200 or not isinstance(version_data, dict):
        raise RuntimeError(f"CDP /json/version failed with HTTP {v_status}")
    l_status, targets = fetch(f"{base}/json/list")
    if l_status != 200 or not isinstance(targets, list):
        raise RuntimeError(f"CDP /json/list failed with HTTP {l_status}")

    pages = [
        {"title": t.get("title", ""), "url": t.get("url", ""), "type": t.get("type", "")}
        for t in targets
        if isinstance(t, dict) and t.get("type") == "page"
    ]
    return {
        "status": "ok",
        "browser": version_data.get("Browser", ""),
        "page_count": len(pages),
        "pages": pages,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Validate persistent remote browser configuration")
    parser.add_argument("--env-file", required=True, help="Path to browser env file")
    parser.add_argument("--skip-secret-perms", action="store_true", help="Skip VNC_PASSWORD_FILE stat check")
    args = parser.parse_args(argv)

    env = parse_env_file(Path(args.env_file))
    if args.skip_secret_perms:
        env["STRICT_SECRET_PERMS"] = "0"
    cfg = validate_config(env)
    print(
        json.dumps(
            {
                "status": "ok",
                "container_name": cfg.container_name,
                "profile_volume": cfg.profile_volume,
                "cdp_bind": f"{cfg.cdp_bind_host}:{cfg.cdp_port}",
                "novnc_bind": f"{cfg.novnc_bind_host}:{cfg.novnc_port}",
                "network": cfg.network,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
