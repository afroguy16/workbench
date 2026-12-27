# Reusable persistent remote browser

Author: Tari (Antigravity Agent) · Driver: Jonathan
Updated 26 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented fixed root-controlled lifecycle-helper paths.

## 1. Purpose and API-first rule

Some agent tasks require interacting with a signed-in web UI that provides no API (for example, checking usage consoles or verifying authenticated application views). Relying on an operator's personal laptop Chrome and an interactive SSH tunnel stalls unattended workflows whenever the laptop sleeps or disconnects.

This guide defines an optional, isolated, persistent remote Chromium sidecar that keeps authenticated sessions durable across restarts while preserving strict API-first and human-only security boundaries.

### 1.1 API-first decision guideline

Always prefer scoped APIs, CLIs, or MCP integrations over browser automation:

| Task category | Preferred interface | Why |
| --- | --- | --- |
| GitHub issues, PRs, variables, checks | Scoped REST/GraphQL API or `gh` CLI | Deterministic, auditable, fast, no session cookies. |
| Backend health, database, or metric checks | Scoped service APIs or read-only probes | Zero rendering overhead and no UI flakiness. |
| Authenticated web consoles with no API | Persistent remote browser sidecar | Reuses operator-authenticated session without laptop dependency. |
| Visual UI verification of web apps | Persistent remote browser or ephemeral browser | Inspects live DOM and rendered layout. |

## 2. Architecture and isolation boundaries

The companion container files live in [the remote browser sidecar kit](../sidecars/remote-browser/README.md) and the agent workflow lives in [the persistent remote browser skill](../skills/persistent-remote-browser/SKILL.md).

### 2.1 Persistent profile and container hardening

1. **Durable profile volume:** Chromium runs with `--user-data-dir=/data/profile` backed by a named Docker volume (`workbench_browser_profile`). Cookies, localStorage, and session state survive container restarts and image upgrades.
2. **Unprivileged execution:** The container runs as user `10001:10001` with `cap_drop: [ALL]`, `no-new-privileges:true`, and no Docker socket mount.
3. **Dedicated bridge network:** The service attaches to a dedicated Docker bridge (`remote_browser_net`) with `enable_icc: "false"`.

### 2.2 Authenticated private remote-view endpoint (operator sign-in)

1. Initial sign-in, 2FA, and re-authentication use an authenticated `x11vnc` + `noVNC` endpoint bound strictly to loopback (`127.0.0.1:6080`) or a private host interface behind an authenticated tunnel or reverse proxy.
2. The VNC password is stored in a host-only `0600` file owned by `10001:10001` (`VNC_PASSWORD_FILE`, matching the container's unprivileged UID `10001` so the Compose bind-mounted secret is readable), mounted at `/run/secrets/vnc_password`, and never passed on the command line or committed to any repository. Classic `x11vnc -passwdfile` RFB auth truncates passwords past 8 characters, so operators should use a password of at most 8 characters (and `entrypoint.sh` warns if a longer password is supplied).
3. `entrypoint.sh` waits for the `Xvfb` Unix socket (`/tmp/.X11-unix/X99`) before launching `x11vnc`, and refuses to start if `VNC_PASSWORD_FILE` is missing/empty or if `NOVNC_BIND_HOST` is `0.0.0.0` or `::`.

### 2.3 Private CDP and automation bridge attachment

1. Inside the hardened container (`10001:10001`, `cap_drop: [ALL]`, `no-new-privileges:true`), Chromium launches with `--no-sandbox` and binds `--remote-debugging-port` strictly to container loopback `127.0.0.1` (`INTERNAL_CDP_PORT=9223`). `websockify` likewise binds to container `127.0.0.1` (`INTERNAL_NOVNC_PORT=6081`), while `socat` forwards the Docker bridge-published ports (`9222` and `6080`) onto those container-loopback listeners (`BRIDGE_FORWARD=1`).
2. `docker-compose.yml` publishes `9222` and `6080` strictly on host `127.0.0.1` only (`127.0.0.1:9222:9222`, `127.0.0.1:6080:6080`). Never expose CDP (`9222`) or unauthenticated noVNC (`6080`) on `0.0.0.0` or any public interface.
2. Never expose CDP (`9222`) or unauthenticated noVNC (`6080`) on `0.0.0.0` or any public interface.
3. Existing browser bridges (such as Browse or Chrome DevTools MCP) connect over the private loopback/SSH tunnel or an internal private network segment.

## 3. Human-only approval gates

Agents must never automate or bypass sensitive authentication or account-control steps:

- **Password entry and credential prompts:** Always pause and hand off to the human operator via the authenticated noVNC endpoint.
- **2FA / OTP / WebAuthn / passkey challenges:** Strictly human-only.
- **CAPTCHAs and anti-bot challenges:** Strictly human-only; never attempt automated bypasses.
- **Billing, payment, and account-security changes:** Require explicit operator approval and execution.

Once the operator completes sign-in in the noVNC view and closes the remote-view tab, agents resume unattended read/check tasks against the persisted session.

## 4. Resource bounds and placement

Default resource caps per remote-browser container (configured in `sidecars/remote-browser/browser.env.example` and `docker-compose.yml`):

- `CPU_LIMIT`: `1.0` vCPU (raise to `2.0` on dedicated workers if heavy SPAs lag).
- `MEMORY_LIMIT`: `1g` (`MEMORY_SWAP_LIMIT=1.5g`).
- `SHM_SIZE`: `512m` (required for Chromium tab stability alongside `--disable-dev-shm-usage`).
- `PIDS_LIMIT`: `512`.
- `MIN_FREE_DISK_MIB`: `3072` (reserve at least 2 GiB+ for the durable profile volume and cache growth).
- **Tab hygiene:** Keep at most **2 to 3 open tabs** per session and close finished tabs before ending a task so Chromium stays comfortably inside the `1g` RAM ceiling.

### On-demand lifecycle (`remote-browser-ctl`) and idle hygiene

- On RAM-constrained hosts, keep the container stopped when idle (**0 MB idle RAM** while preserving the named `workbench_browser_profile` volume).
- Install the helper as a root-owned executable and install the Compose kit under root-controlled `/etc/remote-browser/` (`docker-compose.yml` and `browser.env`, with the env file mode `0600`). The helper ignores caller-supplied Compose/env paths, clears the caller environment before invoking Docker, and accepts only `start`, `stop`, or `status`. A host-scoped wrapper or sudoers entry should expose only those three arguments; agents do not need Docker group access or human admin intervention.
- The helper refuses missing, symlinked, non-root-owned, or group/world-writable control files when run as root. The environment file should reference a root-controlled VNC password file.
- Optionally pair `remote-browser-ctl stop` with a host cron or systemd timer for idle auto-stop after inactivity.

### Local vs separate worker placement

- **Co-located on an existing host:** Acceptable only when the host has >= 2 GiB spare RAM, >= 3 GiB free disk, and loopback-only binding (`127.0.0.1`) is sufficient.
- **Separate worker host/VM:** Recommended when running heavy multi-tab browser checks or when isolating browser session artifacts from production application hosts.

## 5. Verification checklist

Before relying on a deployed remote browser instance:

1. **Configuration validation:** Run `python3 sidecars/remote-browser/browser_config.py --env-file <host-env-file>` and confirm `status: ok` with loopback/private binds and `0600` secret permissions.
2. **Session persistence across restart:** Sign in to a non-sensitive test page via the authenticated noVNC endpoint, restart the container (`docker compose restart remote-browser`), and confirm the session cookie/state remains intact.
3. **Agent attach and read check:** Attach via the private CDP endpoint (`verify_cdp_endpoint("http://127.0.0.1:9222")`) and verify an agent can list and read a non-sensitive test page.
4. **No public exposure:** Confirm `ss -tulpn` / port scan shows `9222` and `6080` bound only to `127.0.0.1` (or private internal interface), never `0.0.0.0`.
