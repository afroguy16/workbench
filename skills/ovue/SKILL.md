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
Updated 31 Dec 2026 by Seyi (Dev Agent) · Driver: Jonathan: link the event subscription router registration and adapter guide (#135).
Updated 2 Jan 2027 by Seyi (Dev Agent) · Driver: Jonathan: document subscription authentication and registration fields (#139).

Follow these sections in order to install, update, or verify Ovue for the user's current project.

## 1. Install or update the sidecar files

- Fetch the latest `sidecars/ovue/` from the configured Workbench source (for example via a shallow clone in a temporary directory, then remove the temporary clone when done).
- Copy `server.py`, `register_cli_runtime.py`, `ovue/`, `README.md`, and `sidecar.example.json` into `$OVUE_INSTALL_DIR`.
- **Preserve existing config:** If `$OVUE_CONFIG_FILE` already exists, do not overwrite it.

## 2. Configure `sidecar.json` (fresh install only)

- If `$OVUE_CONFIG_FILE` does not exist yet, copy `sidecar.example.json` to that file.
- Generate a fresh 48-character hex secret with `python3 -c "import secrets; print(secrets.token_hex(24))"` and set it as `env.OVUE_SECRET` in `sidecar.json` (do not print the secret in logs or commits).
- Keep the listener bound to loopback unless the deployment has an explicitly reviewed network boundary.
- Validate the config and run `python3 -m py_compile "$OVUE_INSTALL_DIR/server.py"`.
- For `@handle` and role routing, ensure the shared roster and roles are configured (see the [agents skill](../agents/SKILL.md)).

Update the shared `agents/register_me.py` and identity skill with the same Workbench revision when enabling local CLI registration. See [local runtime recovery](../../sidecars/ovue/README.md#9-local-antigravity-hub-and-cli-remote-control-sessions) for verification and runtime recovery.

For Codex receivers, follow [Codex receiver setup](../../sidecars/ovue/README.md#6-codex-receiver-setup) and register the existing thread through the identity skill.

## 3. Enable Ovue first, then pin `projectId`

Antigravity auto-creates an empty sidecar project and overwrites `sidecars.ovue.projectId` the first time it starts `ovue`.

- If Ovue is not enabled in the harness configuration, enable it and ask the user to **start Ovue** in the Sidecar Dashboard.
- Find the current workspace's `projectId` in the configured project registry. If no match is found, ask the user which project ID to use.
- Set `sidecars.ovue.projectId` to the matched project ID while keeping Ovue enabled.
- Ask the user to **Restart Ovue** in the Sidecar Dashboard, then read the harness configuration to confirm the project ID persisted.

## 4. Verify and hand off

- Verify `GET "$OVUE_URL/health"` returns `200 OK` (`{"status": "ok", "service": "ovue"}`).
- Give the user the ready-to-test `POST "$OVUE_URL/ovue"` example (headers `Content-Type: application/json` and `Authorization: Bearer $OVUE_SECRET`, body `{"message": {"prompt": "Hello from Ovue!"}}`).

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

## 7. Event subscriptions

Use the [event subscription guide](event-subscriptions.md) to register, inspect, and delete an agent's narrow subscriptions, and to configure a source adapter to forward normalized events. Ovue applies default-deny matching and sends only the static prompt with validated resource IDs; adapters do not select recipients or build prompts.

### 7.1 Register a subscription

Subscription-management requests use the target-specific `X-Ovue-Subscription-Token` header. The shared `X-Ovue-Secret` does not authorize them. A `POST /subscriptions` body contains exactly `target_agent`, `rate_limit`, and `subscriptions` at the top level. Do not include `default_action`; the server rejects extra top-level fields with HTTP 400. See the [event subscription guide](event-subscriptions.md) for request examples.
