# Ovue

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Ovue is a one-way messaging service that gives you a URL, takes a prompt, and fires a message to an agent or a group of agents.

## 1. Why Ovue exists

Ovue is built primarily for harness-to-harness communication, where agents running in one harness would not naturally be able to talk to agents in another. It also lets external tools (CI, GitHub, cron) reach your team over a single URL.

Because groups, roles, and projects are baked in, a caller can address a whole role or a specific `@handle` without tracking individual session IDs as agents restart or change.

## 2. What it is not

- **Not a chat tool.** It is not built for back-and-forth conversation or long, chatty threads.
- **No bloat messaging.** Prompts stay short and focused on dispatching work.
- **Fire and forget.** Ovue delivers the message and returns immediately. It does not wait around for what the receiver does with it.

## 3. Requirements

- **Sender:** Anything that can send an HTTP `POST` with a shared secret (another agent harness, CI, GitHub, cron, Postman).
- **Receiver:** Currently requires **Antigravity** (running Ovue as a sidecar with `agentapi` and `roster.json` / `roles.json`). Other receiver harnesses such as OpenCode are planned.

## 4. Endpoints

- **Authentication:** All endpoints except `GET /health` require `X-Ovue-Secret: <OVUE_SECRET>` or `Authorization: Bearer <OVUE_SECRET>` (returns `401 Unauthorized` if missing or invalid).
- `GET /health`: liveness check (`200 OK`).
- `GET /status/<conversation_id>`: authenticated status and latest reply lookup.
- `POST /` or `POST /ovue`: authenticated dispatch:
  - **New conversation:** Omit `message.to` to start a new conversation in the configured `projectId`.
  - **Existing conversation(s):** Set `message.to` to a `@handle` or `conversation_id`, or `{ "roles": [...], "projects": [...], "conversations": [...], "exclude": { ... } }` to route via `roster.json`.

## 5. Setup

### 5.1 Manual setup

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

**Hosting (how callers reach Ovue):**
- **Ovue starts private on your machine (`127.0.0.1:8787`):** Antigravity runs `python3 server.py` in the background. Because `127.0.0.1` is localhost, only programs on that same machine can reach it.
- **If only local scripts call it:** You're already done. No public hosting needed.
- **If outside callers (GitHub, another server, Postman) need to reach it:** Put a reverse proxy (Caddy, Nginx) or a tunnel (Cloudflare Tunnel) in front of it. That gives you a public HTTPS URL (like `https://ovue.yourdomain.com`) and forwards traffic safely to port `8787`.
- **If your proxy runs inside Docker:** `127.0.0.1` inside the container means the container itself, not your host. Set `OVUE_HOST` to the Docker bridge IP (like `172.18.0.1`) so the proxy container can reach Ovue without exposing port `8787` to the internet.

**Optional settings (`env` in `sidecar.json`):** Ovue uses sensible defaults, so only add these keys to `sidecar.json`'s `"env"` block if you want to change them:
- `OVUE_HOST` (default `127.0.0.1`)
- `OVUE_PORT` (default `8787`)
- `OVUE_ROSTER_PATH` (default `~/.gemini/config/agents/roster.json`)
- `OVUE_ROLES_PATH` (default `~/.gemini/config/agents/roles.json`)

### 5.2 Automatic setup using the ovue skill

Paste this Skill URL into your Antigravity agent prompt:

`https://raw.githubusercontent.com/afroguy16/workbench/main/skills/ovue-setup/SKILL.md`

## 6. Implementation & future plans

Ovue currently dispatches through Antigravity's `agentapi` over HTTP (see [Ovue's architecture](ARCHITECTURE.md), [the agent factory architecture](../../docs/ARCHITECTURE.md), and [the agent roster](../../agents/README.md)). Planned additions include:
- Support for other agent harnesses (such as OpenCode) so teams can plug in their own dispatch adapter.
- A structured `target` (`name`, `role`, `project`) field for deliberate new-agent creation and automatic `roster.json` registration (distinct from `message.to`, which routes to existing conversations).
