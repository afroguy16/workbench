# Ovue

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented Codex delivery and verification.
Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented the verified desktop writer limitation.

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
- **Receiver:** Registered Antigravity sessions use `agentapi`. Registered Codex sessions use the local Codex CLI app-server. Both use the shared roster and roles.

## 4. Endpoints

- **Authentication:** All endpoints except `GET /health` require `X-Ovue-Secret: <OVUE_SECRET>` or `Authorization: Bearer <OVUE_SECRET>` (returns `401 Unauthorized` if missing or invalid).
- `GET /health`: liveness check (`200 OK`).
- `GET /status/<conversation_id>`: authenticated status and latest reply lookup for Antigravity. Codex returns `501` with `status_supported: false` and null status fields.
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
- `OVUE_CODEX_BIN` (default `codex` on PATH), the local Codex executable

### 5.2 Automatic setup using the ovue skill

Paste this Skill URL into your Antigravity agent prompt:

`https://raw.githubusercontent.com/afroguy16/workbench/main/skills/ovue/SKILL.md`

## 6. Codex receiver setup

Run Ovue as the same OS user and on the same host as the signed-in Codex CLI. The CLI must have access to the persisted thread and its workspace using the same `CODEX_HOME` as the session. Check `codex login status` and `codex --version` without printing credentials. Keep authentication in the Codex credential store and the Ovue secret in host-local configuration outside the repository.

Register an existing Codex thread through the [identity skill](../../skills/identity/SKILL.md). The shared roster entry includes `harness: "codex"`, the thread UUID in `conversation_id`, and the absolute `workspace_path` alongside the existing name, role and project IDs. Legacy entries without `harness` continue to use Antigravity. Ovue rejects unsupported harnesses and mismatched thread workspaces.

The adapter uses the [Codex app-server protocol](https://learn.chatgpt.com/docs/app-server) over local stdio. It reads the registered thread, verifies its ID and working directory, resumes it, and requests a turn. A successful response means the turn was accepted. It does not confirm completion. Interactive approvals are unsupported and are never granted by Ovue.

### 6.1 Verify delivery

Use an idle, disposable Codex test thread in the target workspace. The opt-in check registers it in a temporary shared roster, recovers its profile and sends a bounded prompt through the HTTP endpoint. It checks the reply marker and working directory without printing conversation content.

```bash
python3 sidecars/ovue/tests/e2e_codex.py --session-id "<test-thread-uuid>" \
  --workspace "<absolute-workspace-path>" --confirm-test-session
```

The check sends a real Codex turn and may consume model usage. It does not create a thread. Do not select an active or production thread.

### 6.2 Troubleshoot

- If the CLI cannot start, check `OVUE_CODEX_BIN`, PATH and the sidecar user's executable permissions.
- If thread lookup fails, check the UUID, local Codex sign-in, `CODEX_HOME` and CLI version. Generate the installed protocol schema with `codex app-server generate-json-schema --out <temporary-directory>` when checking compatibility.
- If the workspace does not match, register the actual thread working directory and verify the project mapping. Ovue refuses to send to a different directory.
- A desktop thread is available only if the local CLI can read its persisted history. Remote, unavailable or incompatible desktop threads cannot be resumed by this adapter. The adapter does not attach to a live desktop UI. A separate app-server can report `notLoaded` for a thread that is active in another client. That status cannot establish global idleness. Confirm the thread is idle independently before sending.
- An idle desktop thread can still have an active writer. In the Eghwo remote workspace, a separate app-server returned `-32600` with `already has an active writer` on resume. Ovue returns an error without starting a turn. Close the thread in its owning client and retry after the writer is released. For the disposable verification thread, archiving and restoring it through the desktop app released the writer and the subsequent Ovue check passed. Only archive a thread when that action is appropriate. The adapter never archives or takes ownership of a thread automatically.
- If delivery times out, inspect the target session before retrying. An acknowledgement can be lost after a turn starts. Ovue does not retry automatically.
- If a turn needs approval or fails after acceptance, inspect the Codex session directly. Ovue does not expose Codex status or replies through the status endpoint.

## 7. Implementation

See [Ovue architecture](ARCHITECTURE.md) for routing and process boundaries. New conversations still use the configured Antigravity default project. Automatic Codex session creation is outside this service's scope.
