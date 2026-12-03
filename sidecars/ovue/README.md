# Ovue

Author: Ovie (Antigravity Agent) · Driver: Jonathan

## 1. Purpose

1.1 Ovue is the HTTP ingress sidecar for [the agent factory](../../docs/ARCHITECTURE.md). It lets external callers (CI, GitHub, Postman, automation) start agent conversations, message active agents by `@handle`, role, or project, and check conversation status without knowing internal session IDs.

## 2. Package Layout

2.1 `server.py` — 8-line entrypoint that loads `Config.from_env()` and starts the HTTP server.

2.2 `ovue/` modules:
- `config.py` — environment variable configuration (`OVUE_*`, `ROSTER_PATH`, `ROLES_PATH`, `PROJECTS_DIR`, `BRAIN_DIR`).
- `auth.py` — constant-time shared-secret validation (`X-Webhook-Secret` or `Authorization: Bearer`).
- `registry.py` — loads `roster.json`, `roles.json`, and `projects/*.json` into `@handle` maps.
- `routing.py` — parses `message.to` (`conversations`, `roles`, `projects`, `exclude`) and selects target agents.
- `payload.py` — parses and validates incoming JSON/text payloads into a `Message`.
- `dispatch.py` — coordinates `new-conversation` and `send-message` delivery.
- `agentapi.py` — thin wrapper around the `agentapi` CLI.
- `conversations.py` — reads conversation state and latest replies via `ConversationService` or transcript logs.
- `http.py` — thin `ThreadingHTTPServer` handler wiring auth, parsing, and dispatch.

## 3. Setup on a New Host

3.1 Copy `sidecars/ovue/` to `~/.gemini/config/sidecars/<sidecar-id>/`.

3.2 Copy `sidecar.example.json` to `sidecar.json` and replace `OVUE_SECRET` with a freshly generated secret (for example `python3 -c "import secrets; print(secrets.token_hex(24))"`).

3.3 Enable the sidecar in `~/.gemini/config/config.json` with your target `projectId`:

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

3.4 Optional environment overrides in `sidecar.json`:
- `OVUE_HOST` (default `127.0.0.1`; set to your bridge/gateway IP if behind a containerized reverse proxy)
- `OVUE_PORT` (default `8787`)
- `OVUE_ROSTER_PATH` (default `~/.gemini/config/agents/roster.json`)
- `OVUE_ROLES_PATH` (default `~/.gemini/config/agents/roles.json`)

## 4. Endpoints

4.1 `GET /health` — liveness check (`200 OK`).

4.2 `GET /status/<conversation_id>` — authenticated status and latest reply lookup.

4.3 `POST /` or `POST /webhook` — authenticated dispatch:
- Omit `message.to` to start a new conversation.
- Set `message.to` to a `@handle` or `conversation_id`, or `{ "roles": [...], "projects": [...], "conversations": [...], "exclude": { ... } }` to route via `roster.json`.
