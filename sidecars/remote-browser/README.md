# Persistent Remote Browser Sidecar Kit

Author: Tari (Antigravity Agent) · Driver: Jonathan

This directory contains the reusable, isolated container configuration and validation tools for running an optional persistent Chromium browser with a durable profile volume, authenticated noVNC operator sign-in, and private-only CDP/bridge attachment.

Read [the persistent remote browser guide](../../docs/persistent-remote-browser.md) for the API-first policy, human-only approval gates, resource bounds, and verification steps.

## 1. Files

- `Dockerfile` and `entrypoint.sh`: Unprivileged (`10001:10001`) Chromium (`--no-sandbox` inside the isolated container) + Xvfb (with readiness wait on `/tmp/.X11-unix/X99`) + x11vnc + noVNC + `socat` bridge-port forwarding container that refuses public wildcard bindings (`0.0.0.0` / `::`) or missing VNC password files and warns when `VNC_PASSWORD_FILE` exceeds the 8-character classic RFB limit.
- `docker-compose.yml`: Isolated Compose service with `cap_drop: [ALL]`, `no-new-privileges:true`, loopback-only host port bindings (`127.0.0.1`), bounded CPU (`1.0`), RAM (`1g`), swap (`1.5g`), `shm_size` (`512m`), and PIDs (`512`), dedicated bridge network (`enable_icc: "false"`), durable named profile volume (`remote_browser_profile`), and a `10001:10001` `0600` file-backed `VNC_PASSWORD_FILE` secret.
- `remote-browser-ctl`: Scoped on-demand helper (`start | stop | status`) targeting only `remote-browser` so agents can wake/stop the container (0 MB idle RAM, persistent profile preserved, no Docker group access needed when wrapped by a scoped host command).
- `browser.env.example`: Placeholder configuration template (zero real secrets or private host details).
- `browser_config.py`: Pure Python 3 stdlib configuration validator and private CDP readiness checker.
- `tests/test_remote_browser.py`: Automated unit tests covering config validation, public/unauthenticated bind rejection, profile persistence, and private CDP attach verification.

## 2. Running automated checks

```bash
python3 -m unittest discover -s sidecars/remote-browser/tests -v
python3 sidecars/remote-browser/browser_config.py --env-file sidecars/remote-browser/browser.env.example --skip-secret-perms
bash -n sidecars/remote-browser/entrypoint.sh
bash -n sidecars/remote-browser/remote-browser-ctl
```
