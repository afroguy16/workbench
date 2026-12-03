---
name: ovue-setup
description: Install and configure the Ovue webhook sidecar for the user's current Antigravity project on this machine. Use when the user pastes this skill URL or asks to set up Ovue.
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

## 3. Enable Ovue for the active project

1. Find the `projectId` for the user's current workspace by inspecting `~/.gemini/config/projects/*.json` (matching the current workspace folder URI). If no match is found, ask the user which `projectId` to use.
2. Update `~/.gemini/config/config.json` to add or update `"ovue"` under `"sidecars"`:

```json
{
  "sidecars": {
    "ovue": {
      "enabled": true,
      "projectId": "<matched-project-uuid>"
    }
  }
}
```

3. Validate `sidecar.json`, `config.json`, and `python3 -m py_compile ~/.gemini/config/sidecars/ovue/server.py`.

## 4. Verify and hand off

1. Ask the user to start or restart **Ovue** in the Sidecar Dashboard (`sidecar://dashboard`).
2. Verify `GET http://127.0.0.1:8787/health` returns `200 OK` (`{"status": "ok", "service": "ovue"}`).
3. Give the user the ready-to-test `POST http://127.0.0.1:8787/webhook` example (headers `Content-Type: application/json` and `X-Webhook-Secret` from `~/.gemini/config/sidecars/ovue/sidecar.json`, body `{"message": {"prompt": "Hello from Ovue!"}}`).
