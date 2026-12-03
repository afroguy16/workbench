---
name: ovue-setup
description: Install and configure the Ovue sidecar for the user's current Antigravity project on this machine. Use when the user pastes this skill URL or asks to set up Ovue.
---

# Ovue Setup Skill

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Follow these steps in order to install and verify Ovue for the user's current project.

## 1. Install the sidecar files

1. Check whether `~/.gemini/config/sidecars/ovue/server.py` already exists.
2. If not, fetch `sidecars/ovue/` from `https://github.com/afroguy16/workbench` (for example via a shallow clone in a temporary directory, copying `sidecars/ovue/` to `~/.gemini/config/sidecars/ovue/`, and removing the temporary clone).

## 2. Configure `sidecar.json`

1. In `~/.gemini/config/sidecars/ovue/`, copy `sidecar.example.json` to `sidecar.json` if `sidecar.json` does not exist yet.
2. Generate a fresh 48-character hex secret with `python3 -c "import secrets; print(secrets.token_hex(24))"` and set it as `env.OVUE_SECRET` in `sidecar.json` (do not print the secret in logs or commits).
3. Keep `OVUE_HOST` as `127.0.0.1` and `OVUE_PORT` as `8787` unless the user asks for another host/port (for example, a Docker bridge IP for a containerized reverse proxy).
4. Validate `sidecar.json` and `python3 -m py_compile ~/.gemini/config/sidecars/ovue/server.py`.

## 3. Enable Ovue first, then pin `projectId`

Antigravity auto-creates an empty sidecar project and overwrites `sidecars.ovue.projectId` the first time it starts `ovue`. To prevent new conversations from landing in that empty `ovue` project:

1. Enable `"ovue": { "enabled": true }` in `~/.gemini/config/config.json` and ask the user to **start Ovue** in the Sidecar Dashboard (`sidecar://dashboard`).
2. Find the `projectId` for the user's current workspace by inspecting `~/.gemini/config/projects/*.json` (matching the current workspace folder URI). If no match is found, ask the user which `projectId` to use.
3. Update `sidecars.ovue.projectId` in `~/.gemini/config/config.json` to `<matched-project-uuid>` (keeping `"enabled": true`), then ask the user to **Restart Ovue** in `sidecar://dashboard`.
4. Read `~/.gemini/config/config.json` again to confirm `sidecars.ovue.projectId` still equals `<matched-project-uuid>`.

## 4. Verify and hand off

1. Verify `GET http://127.0.0.1:8787/health` returns `200 OK` (`{"status": "ok", "service": "ovue"}`).
2. Give the user the ready-to-test `POST http://127.0.0.1:8787/ovue` example (headers `Content-Type: application/json` and `X-Ovue-Secret` from `~/.gemini/config/sidecars/ovue/sidecar.json`, body `{"message": {"prompt": "Hello from Ovue!"}}`).
