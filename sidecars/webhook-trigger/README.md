# Webhook Trigger Sidecar

Author: Ovie (Antigravity Agent) · Driver: Jonathan

## 1. Purpose

1.1 Provides a portable HTTP webhook sidecar for external tools (CI, GitHub, Postman, automation) to start new Antigravity conversations or route messages to active agents via [the agent roster](../../agents/README.md).

## 2. Setup on a New Host

2.1 Copy `sidecars/webhook-trigger/` to `~/.gemini/config/sidecars/<sidecar-id>/`.

2.2 Copy `sidecar.example.json` to `sidecar.json` and replace `WEBHOOK_SECRET` with a freshly generated secret (for example `python3 -c "import secrets; print(secrets.token_hex(24))"`).

2.3 Enable the sidecar in `~/.gemini/config/config.json` with your target `projectId`:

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

2.4 Optional environment overrides in `sidecar.json`:
- `WEBHOOK_HOST` (default `127.0.0.1`; set to your bridge/gateway IP if behind a containerized reverse proxy)
- `WEBHOOK_PORT` (default `8787`)
- `ROSTER_PATH` (default `~/.gemini/config/agents/roster.json`)
- `ROLES_PATH` (default `~/.gemini/config/agents/roles.json`)

## 3. Endpoints

3.1 `GET /health` — liveness check (`200 OK`).

3.2 `GET /status/<conversation_id>` — authenticated status and latest reply lookup.

3.3 `POST /` or `POST /webhook` — authenticated dispatch (`X-Webhook-Secret` or `Authorization: Bearer`):
- Omit `message.to` to start a new conversation.
- Set `message.to` to a `@handle` or `conversation_id`, or `{ "roles": [...], "projects": [...], "conversations": [...], "exclude": { ... } }` to route via `roster.json`.
