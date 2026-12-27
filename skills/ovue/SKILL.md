---
name: ovue
description: Install, update, configure, and verify the Ovue sidecar for the user's current Antigravity project on this machine. Use when setting up, updating, configuring, or testing Ovue and its @handle or role routing.
---

# Ovue Skill

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: linked Codex receiver setup.
Updated 23 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: include the CLI runtime helper in updates.
Updated 26 Dec 2026 by Ebi (Antigravity Agent) · Driver: Jonathan: add Ovue Scheduler composition dos and don'ts.
Updated 27 Dec 2026 by Tari (Antigravity Agent) · Driver: Jonathan: document Traffic Control 4-action interface, 4 states, write-only Event Log, and scheduler chore boundary (#130).

Follow these sections in order to install, update, or verify Ovue for the user's current project.

## 1. Install or update the sidecar files

- Fetch the latest `sidecars/ovue/` from `https://github.com/afroguy16/workbench` (for example via a shallow clone in a temporary directory, then remove the temporary clone when done).
- Copy `server.py`, `register_cli_runtime.py`, `ovue/`, `README.md`, and `sidecar.example.json` into `~/.gemini/config/sidecars/ovue/`.
- **Preserve existing config:** If `~/.gemini/config/sidecars/ovue/sidecar.json` already exists, do not overwrite it.

## 2. Configure `sidecar.json` (fresh install only)

- If `~/.gemini/config/sidecars/ovue/sidecar.json` does not exist yet, copy `sidecar.example.json` to `sidecar.json`.
- Generate a fresh 48-character hex secret with `python3 -c "import secrets; print(secrets.token_hex(24))"` and set it as `env.OVUE_SECRET` in `sidecar.json` (do not print the secret in logs or commits).
- Keep `OVUE_HOST` as `127.0.0.1` and `OVUE_PORT` as `8787` unless the user asks for another host/port (for example, a Docker bridge IP for a containerized reverse proxy).
- Validate `sidecar.json` and run `python3 -m py_compile ~/.gemini/config/sidecars/ovue/server.py`.
- For `@handle` and role routing, ensure `~/.gemini/config/agents/roster.json` and `roles.json` are set up (see `https://raw.githubusercontent.com/afroguy16/workbench/main/skills/agents/SKILL.md`).

Update the shared `agents/register_me.py` and identity skill with the same Workbench revision when enabling local CLI registration. See [local runtime recovery](../../sidecars/ovue/README.md#9-local-antigravity-hub-and-cli-remote-control-sessions) for verification and runtime recovery.

For Codex receivers, follow [Codex receiver setup](../../sidecars/ovue/README.md#6-codex-receiver-setup) and register the existing thread through the identity skill.

## 3. Enable Ovue first, then pin `projectId`

Antigravity auto-creates an empty sidecar project and overwrites `sidecars.ovue.projectId` the first time it starts `ovue`.

- If `"ovue"` is not yet enabled in `~/.gemini/config/config.json`, add `"ovue": { "enabled": true }` and ask the user to **start Ovue** in the Sidecar Dashboard (`sidecar://dashboard`).
- Find the `projectId` for the user's current workspace by inspecting `~/.gemini/config/projects/*.json` (matching the current workspace folder URI). If no match is found, ask the user which `projectId` to use.
- If `sidecars.ovue.projectId` in `~/.gemini/config/config.json` does not equal `<matched-project-uuid>`, set it to `<matched-project-uuid>` (keeping `"enabled": true`).
- Ask the user to **Restart Ovue** in `sidecar://dashboard` (whether this was a fresh install or an update), then read `~/.gemini/config/config.json` to confirm `sidecars.ovue.projectId` still equals `<matched-project-uuid>`.

## 4. Verify and hand off

- Verify `GET http://127.0.0.1:8787/health` returns `200 OK` (`{"status": "ok", "service": "ovue"}`).
- Give the user the ready-to-test `POST http://127.0.0.1:8787/ovue` example (headers `Content-Type: application/json` and `X-Ovue-Secret` from `~/.gemini/config/sidecars/ovue/sidecar.json`, body `{"message": {"prompt": "Hello from Ovue!"}}`).

## 5. Schedule composition dos and don'ts

Keep Ovue Scheduler usage predictable and low-noise without rigid templates:

- **Do** match `interval_seconds` to the workload (for example, `180`–`300` seconds for a live deploy check; `7200`–`43200` seconds for standing pulses or standups).
- **Do** bound every temporary or hot-work schedule: `max_runs` caps successful deliveries, while `expires_at` guarantees a hard stop even if deliveries keep failing (set `expires_at` whenever a hard stop is required).
- **Do** write an explicit, self-contained action checklist in `prompt` (avoid vague prompts like `"check status"`, since the receiver may wake after a context reset).
- **Don't** broadcast standing schedules to `@all` or idle agents; target the accountable owner (such as `@tpm` or `@cos`) who pulls in only active agents.
- **Don't** stack duplicate schedules; inspect `GET /schedules` first, and pause or archive finished schedules.

## 6. Wakeup architecture: Scheduler vs. Traffic Control

- **`scheduler.py` (recurring chores only):** Fixed-interval maintenance and standing checks (`POST /schedules`, `GET /schedules`). Do not use schedules to track task handoffs or stalls.
- **`traffic_control.py` (task stopwatch, status board, and Event Log):**
  - **4 universal states:** `active`, `blocked` (`unblocker`, `reason`), `paused`, and `done`.
  - **4 per-task actions:** `start` / update (`POST /traffic-control/tasks`), `reset` countdown `X` (`POST /traffic-control/tasks/<id>/reset`), `state` / `handoff` (`POST /traffic-control/tasks/<id>/state` or `/handoff`), and `inquire` (`POST /traffic-control/tasks/<id>/inquire`), plus per-task and global `pause` / `resume`.
  - **Write-only Event Log:** Every state/clock write or active `inquire` appends an immutable event (`{id, task_id, type, actor, at, data}`); pure `GET` reads never write events, and `last_event` is derived on read.
