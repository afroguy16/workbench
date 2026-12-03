# Ovue

Author: Ovie (Antigravity Agent) · Driver: Jonathan

## 1. Why Ovue exists

Agents inside the same harness can talk to each other directly, but external tools and agents running in other harnesses cannot reach them. When you run a whole team of agents, wiring every outside trigger to individual session IDs breaks as soon as an agent restarts or changes.

Ovue is a one-way line of communication built for agent teams, not just a single agent. Groups, roles, and projects are baked in, so an outside caller can address a whole role (or a specific `@handle`) without tracking who is currently online.

## 2. What it is not

- **Not a chat tool.** It is not built for back-and-forth conversation or long, chatty threads.
- **No bloat messaging.** Prompts stay short and focused on dispatching work.
- **Fire and forget.** Ovue delivers the message and returns immediately — it does not wait around for what the receiver does with it. (If a caller later wants to check progress, a separate status endpoint exists.)

## 3. Package layout

- `server.py` — 8-line entrypoint that loads `Config.from_env()` and starts the HTTP server.
- `ovue/` modules:
  - `config.py` — environment variable configuration (`OVUE_*`, `ROSTER_PATH`, `ROLES_PATH`, `PROJECTS_DIR`, `BRAIN_DIR`).
  - `auth.py` — constant-time shared-secret validation (`X-Webhook-Secret` or `Authorization: Bearer`).
  - `registry.py` — loads `roster.json`, `roles.json`, and `projects/*.json` into `@handle` maps.
  - `routing.py` — parses `message.to` (`conversations`, `roles`, `projects`, `exclude`) and selects target agents.
  - `payload.py` — parses and validates incoming JSON/text payloads into a `Message`.
  - `dispatch.py` — coordinates `new-conversation` and `send-message` delivery.
  - `agentapi.py` — thin wrapper around the `agentapi` CLI.
  - `conversations.py` — reads conversation state and latest replies via `ConversationService` or transcript logs.
  - `http.py` — thin `ThreadingHTTPServer` handler wiring auth, parsing, and dispatch.

## 4. Endpoints

- `GET /health` — liveness check (`200 OK`).
- `GET /status/<conversation_id>` — authenticated status and latest reply lookup.
- `POST /` or `POST /webhook` — authenticated dispatch:
  - Omit `message.to` to start a new conversation.
  - Set `message.to` to a `@handle` or `conversation_id`, or `{ "roles": [...], "projects": [...], "conversations": [...], "exclude": { ... } }` to route via `roster.json`.

## 5. Implementation & setup (Antigravity sidecar)

On this setup, Ovue runs as an Antigravity background sidecar over HTTP and dispatches messages through `agentapi` (see [the agent factory architecture](../../docs/ARCHITECTURE.md) and [the agent roster](../../agents/README.md)).

1. Copy `sidecars/ovue/` to `~/.gemini/config/sidecars/<sidecar-id>/`.
2. Copy `sidecar.example.json` to `sidecar.json` and replace `OVUE_SECRET` with a freshly generated secret (for example `python3 -c "import secrets; print(secrets.token_hex(24))"`).
3. Enable the sidecar in `~/.gemini/config/config.json` with your target `projectId`:

```json
{
  "sidecars": {
    "<sidecar-id>": {
      "enabled": true,
      "projectId": "<your-project-uuid>"
    }
  }
}
```

Optional environment overrides in `sidecar.json`:
- `OVUE_HOST` (default `127.0.0.1`; set to your bridge/gateway IP if behind a containerized reverse proxy)
- `OVUE_PORT` (default `8787`)
- `OVUE_ROSTER_PATH` (default `~/.gemini/config/agents/roster.json`)
- `OVUE_ROLES_PATH` (default `~/.gemini/config/agents/roles.json`)
