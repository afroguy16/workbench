# Ovue

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented Codex delivery and verification.
Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented the verified desktop writer limitation.
Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented queued Codex delivery.
Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented sender and audience labels.
Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented exclusion labels and invalid sender roles.
Updated 16 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan. Documented new-conversation behavior.
Updated 17 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented timestamps and the Antigravity queue.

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
- `GET /messages/<message_id>`: authenticated Antigravity queue state and original timestamp. The response omits message content.
- `POST /` or `POST /ovue`: authenticated dispatch:
  - **New conversation:** Omit `message.to` to start an Antigravity conversation in its configured default project. See [Starting a new conversation](#41-starting-a-new-conversation).
  - **Existing conversation(s):** Set `message.to` to a `@handle` or `conversation_id`, or `{ "roles": [...], "projects": [...], "conversations": [...], "exclude": { ... } }` to route via `roster.json`.

For agent messages, set `message.from` to the sender's registered `@handle` or session ID. Ovue looks up the sender's role in the shared registry. Both harnesses receive the same prompt, with labels such as the following.

```text
From: @AgentA (Dev)
To: @AgentB, @AgentC, @Dev in @ProjectA
Except: @AgentC, role @QA, project @ProjectB
Sent: 2026-12-17T09:00:00.000Z

Please review the change.
```

The audience shows the requested selectors before expansion. The `Except` label shows explicit exclusions and identifies the sender when the route selects it. Role and project filters match together, named agents are added, and each remaining agent receives one message. A missing or unregistered sender has no `From` label. A registered sender with a missing or unknown role causes HTTP 503 before delivery. Optional top-level `id` fields appear separately as `Caller` metadata. The shared secret authorizes the request and does not independently authenticate the claimed sender. The `Sent` timestamp is the UTC time Ovue accepted the message. It stays the same when delivery is delayed.

### 4.1 Starting a new conversation

A request without `message.to` starts a new Antigravity conversation.

```json
{
  "message": {
    "prompt": "Hello"
  }
}
```

Antigravity chooses its configured default project. This can be the Ovue project. The request cannot select a different project or create a new Codex thread.

To reach an existing agent on either harness, provide a recipient in `message.to`. A `projects` selector filters registered agents and does not set the project for a new conversation.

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
- `OVUE_QUEUE_PATH` (default `~/.local/state/ovue/queue.sqlite3` expanded to an absolute path), the private Antigravity queue database

### 5.2 Automatic setup using the ovue skill

Paste this Skill URL into your Antigravity agent prompt:

`https://raw.githubusercontent.com/afroguy16/workbench/main/skills/ovue/SKILL.md`

## 6. Codex receiver setup

Run Ovue as the same OS user and on the same host as the signed-in Codex CLI. The CLI must have access to the persisted thread and its workspace using the same `CODEX_HOME` as the session. Check `codex login status` and `codex --version` without printing credentials. Keep authentication in the Codex credential store and the Ovue secret in host-local configuration outside the repository.

Register an existing Codex thread through the [identity skill](../../skills/identity/SKILL.md). The shared roster entry includes `harness: "codex"`, the thread UUID in `conversation_id`, and the absolute `workspace_path` alongside the existing name, role and project IDs. Legacy entries without `harness` continue to use Antigravity. Ovue rejects unsupported harnesses and mismatched thread workspaces.

The adapter reads the registered thread through the [Codex app-server protocol](https://learn.chatgpt.com/docs/app-server) and checks its ID and working directory. It then uses [`codex queue --resume`](https://learn.chatgpt.com/docs/developer-commands) to send a follow-up through the local Codex daemon. The daemon must be running and able to reach the thread. Ovue returns `delivery_state: "queued"` when Codex acknowledges the queue request. This does not confirm that the agent read or completed the message. Interactive approvals remain subject to Codex's normal controls.

The CLI accepts the message as a command argument. Run Ovue on a trusted host where other users cannot inspect its processes. Ovue does not log the message.

### 6.1 Verify delivery

Use an idle, disposable Codex test thread in the target workspace. The opt-in check registers it in a temporary shared roster, recovers its profile and sends a bounded prompt through the HTTP endpoint. It checks the reply marker and working directory without printing conversation content.

```bash
python3 sidecars/ovue/tests/e2e_codex.py --session-id "<test-thread-uuid>" \
  --workspace "<absolute-workspace-path>" --confirm-test-session
```

The check queues a real Codex follow-up and may consume model usage. It does not create a thread. Do not select an active or production thread.

### 6.2 Troubleshoot

- If the CLI cannot start, check `OVUE_CODEX_BIN`, PATH and the sidecar user's executable permissions.
- If thread lookup fails, check the UUID, local Codex sign-in, `CODEX_HOME` and CLI version. Generate the installed protocol schema with `codex app-server generate-json-schema --out <temporary-directory>` when checking compatibility.
- If the workspace does not match, register the actual thread working directory and verify the project mapping. Ovue refuses to send to a different directory.
- The local CLI must be able to read the persisted thread. A separate app-server can report `notLoaded` even while another client owns the thread. Ovue queues follow-ups through the daemon so that it does not open a competing writer.
- If queueing fails, check `codex app-server daemon version`, `codex queue --help` and the local Codex sign-in. A successful CLI exit can still include a warning that resumption failed. Ovue reports this as uncertain and does not retry.
- A timeout or unrecognized acknowledgement can leave a message queued. Check the target chat before retrying to avoid duplicate messages. Ovue does not retry automatically.
- If a turn needs approval or fails after acceptance, inspect the Codex session directly. Ovue does not expose Codex status or replies through the status endpoint.

## 7. Implementation

See [Ovue architecture](ARCHITECTURE.md) for routing and process boundaries. New conversations still use the configured Antigravity default project. Automatic Codex session creation is outside this service's scope.

## 8. Antigravity queue operations

Antigravity responses include `delivery_state: "queued"`, a `message_id` and a
`message_url`. The response confirms durable acceptance by Ovue. The message
endpoint reports `pending`, `sending`, `uncertain`, `delivered` or `discarded`.
A delivered state means the Antigravity command acknowledged the send. It does
not confirm that the agent read the message. The response's `sent` count
includes accepted queue entries.

The worker waits for an explicit idle state and preserves arrival order for
each recipient. Missing or unknown status leaves messages pending. The idle
check and send are separate operations, so a new turn can start between them.
See [the architecture guide](ARCHITECTURE.md#8-message-time-and-antigravity-queue)
for the limitation and the live verification result.

Use an absolute queue path in a directory owned by the Ovue user with mode
`0700`. The database and lock file must be owned by that user with mode
`0600`. The database contains pending message content in plaintext. Protect
backups and the host account accordingly. Completed or discarded entries
clear their content from the database row. The service refuses an insecure
directory or file and permits one worker per database.

Inspect active entries from `sidecars/ovue` using the service account.

```bash
python3 -m ovue.delivery.queue_admin --db "$HOME/.local/state/ovue/queue.sqlite3" list
python3 -m ovue.delivery.queue_admin --db "$HOME/.local/state/ovue/queue.sqlite3" inspect "<message-id>"
```

Check the recipient's conversation before resolving an uncertain send. Choose
`delivered` if it arrived, `discard` to remove it, or `retry` only if it did not
arrive. Retrying can duplicate a message if the outcome was misjudged. A pending
entry can also be discarded. The command displays metadata only.

```bash
python3 -m ovue.delivery.queue_admin --db "$HOME/.local/state/ovue/queue.sqlite3" \
  resolve "<message-id>" --decision delivered
```
