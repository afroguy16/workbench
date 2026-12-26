# Persistent Remote Browser Sidecar Kit

Author: Tari (Antigravity Agent) · Driver: Jonathan

This directory contains the reusable, isolated container configuration and validation tools for running an optional persistent Chromium browser with a durable profile volume, authenticated noVNC operator sign-in, and private-only CDP/bridge attachment.

Read [the persistent remote browser guide](../../docs/persistent-remote-browser.md) for the API-first policy, human-only approval gates, resource bounds, and verification steps.

## 1. Files

- `Dockerfile` and `entrypoint.sh`: Unprivileged (`10001:10001`) Chromium + Xvfb + x11vnc + noVNC container that refuses public wildcard bindings (`0.0.0.0` / `::`) or missing VNC password files.
- `docker-compose.yml`: Isolated Compose service with `cap_drop: [ALL]`, `no-new-privileges:true`, loopback-only port bindings (`127.0.0.1`), bounded CPU/RAM/`shm_size`/PIDs, dedicated bridge network (`enable_icc: "false"`), durable named profile volume (`remote_browser_profile`), and a `10001:10001` `0600` file-backed `VNC_PASSWORD_FILE` secret.
- `browser.env.example`: Placeholder configuration template (zero real secrets or private host details).
- `browser_config.py`: Pure Python 3 stdlib configuration validator and private CDP readiness checker.
- `tests/test_remote_browser.py`: Automated unit tests covering config validation, public/unauthenticated bind rejection, profile persistence, and private CDP attach verification.

## 2. Running automated checks

```bash
python3 -m unittest discover -s sidecars/remote-browser/tests -v
python3 sidecars/remote-browser/browser_config.py --env-file sidecars/remote-browser/browser.env.example --skip-secret-perms
bash -n sidecars/remote-browser/entrypoint.sh
```
