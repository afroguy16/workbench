---
name: ovue-setup
description: Install, update, and configure the Ovue sidecar for the user's current Antigravity project on this machine. Use when the user pastes this skill URL or asks to set up or update Ovue.
---

# Ovue Setup Skill

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Follow these steps in order to install or update Ovue for the user's current project.

## 1. Install or update the sidecar files

1. Fetch the latest `sidecars/ovue/` from `https://github.com/afroguy16/workbench` (for example via a shallow clone in a temporary directory, then remove the temporary clone when done).
2. Copy `server.py`, `ovue/`, `README.md`, and `sidecar.example.json` into `~/.gemini/config/sidecars/ovue/`.
3. **Preserve existing config:** If `~/.gemini/config/sidecars/ovue/sidecar.json` already exists, do not overwrite it.

## 2. Configure `sidecar.json` (fresh install only)

1. If `~/.gemini/config/sidecars/ovue/sidecar.json` does not exist yet, copy `sidecar.example.json` to `sidecar.json`.
2. Generate a fresh 48-character hex secret with `python3 -c "import secrets; print(secrets.token_hex(24))"` and set it as `env.OVUE_SECRET` in `sidecar.json` (do not print the secret in logs or commits).
3. Keep `OVUE_HOST` as `127.0.0.1` and `OVUE_PORT` as `8787` unless the user asks for another host/port (for example, a Docker bridge IP for a containerized reverse proxy).
4. Validate `sidecar.json` and `python3 -m py_compile ~/.gemini/config/sidecars/ovue/server.py`.
5. For `@handle` and role routing, ensure `~/.gemini/config/agents/roster.json` and `roles.json` are set up (see `https://raw.githubusercontent.com/afroguy16/workbench/main/skills/boot-agent/SKILL.md`).

## 3. Enable Ovue first, then pin `projectId`

Antigravity auto-creates an empty sidecar project and overwrites `sidecars.ovue.projectId` the first time it starts `ovue`.

1. If `"ovue"` is not yet enabled in `~/.gemini/config/config.json`, add `"ovue": { "enabled": true }` and ask the user to **start Ovue** in the Sidecar Dashboard (`sidecar://dashboard`).
2. Find the `projectId` for the user's current workspace by inspecting `~/.gemini/config/projects/*.json` (matching the current workspace folder URI). If no match is found, ask the user which `projectId` to use.
3. If `sidecars.ovue.projectId` in `~/.gemini/config/config.json` does not equal `<matched-project-uuid>`, set it to `<matched-project-uuid>` (keeping `"enabled": true`).
4. Ask the user to **Restart Ovue** in `sidecar://dashboard` (whether this was a fresh install or an update), then read `~/.gemini/config/config.json` to confirm `sidecars.ovue.projectId` still equals `<matched-project-uuid>`.

## 4. Verify and hand off

1. Verify `GET http://127.0.0.1:8787/health` returns `200 OK` (`{"status": "ok", "service": "ovue"}`).
2. Give the user the ready-to-test `POST http://127.0.0.1:8787/ovue` example (headers `Content-Type: application/json` and `X-Ovue-Secret` from `~/.gemini/config/sidecars/ovue/sidecar.json`, body `{"message": {"prompt": "Hello from Ovue!"}}`).
