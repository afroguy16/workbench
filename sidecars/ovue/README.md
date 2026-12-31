# Ovue

Updated 31 Dec 2026 by Seyi (Dev Agent) · Driver: Jonathan: document the default-deny event subscription router.

Updated 26 Dec 2026 by Tolu (Codex Agent) · Driver: Jonathan: document the configurable authenticated GitHub Event Bridge.

Updated 26 Dec 2026 by Tolu (Codex Agent) · Driver: Jonathan: document reusable Traffic Control task heartbeats and transition notifications.

Updated 25 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: document reusable recurring schedules.

Updated 24 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: document CLI wrapper identity verification.

Updated 23 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented local credential destination pinning.

Updated 23 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: documented CLI runtime registration and recovery.

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented Codex delivery and verification.
Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented the verified desktop writer limitation.
Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented queued Codex delivery.
Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented sender and audience labels.
Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented exclusion labels and invalid sender roles.
Updated 16 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan. Documented new-conversation behavior.
Updated 17 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented timestamps and the Antigravity queue.
Updated 22 Dec 2026 by Ima (Antigravity Agent) · Driver: Jonathan: documented Antigravity Remote Agents C1 findings, durable inbox delivery, endpoints, and Network Secrets setup.
Updated 22 Dec 2026 by Ima (Antigravity Agent) · Driver: Jonathan: documented authenticated POST /agents/register endpoint, OVUE_REGISTER_ME_PATH, and retired-name handling.

Ovue is a one-way messaging service that gives you a URL, takes a prompt, and fires a message to an agent or a group of agents.

## 1. Why Ovue exists

Ovue is built primarily for harness-to-harness communication, where agents running in one harness would not naturally be able to talk to agents in another. It also lets external tools (CI, GitHub, cron) reach your team over a single URL.

Because groups, roles, and projects are baked in, a caller can address a whole role or a specific `@handle` without tracking individual session IDs as agents restart or change.

## 2. What it is not

- **Not a chat tool.** It is not built for back-and-forth conversation or long, chatty threads.
- **No bloat messaging.** Prompts stay short and focused on dispatching work.
- **Fire and forget.** Ovue delivers or queues the message and returns immediately. It does not wait around for what the receiver does with it.

## 3. Requirements

- **Sender:** Anything that can send an HTTP `POST` with a shared secret (another agent harness, CI, GitHub, cron, Postman).
- **Receiver:** Registered local Antigravity sessions use `agentapi`. Registered Codex sessions use the local Codex CLI app-server. Registered Antigravity Remote Agents sessions (`harness: "antigravity-remote"`) use Ovue's durable per-recipient inbox. All three use the shared roster and roles.

## 4. Endpoints

- **Authentication:** All endpoints except `GET /health`, the HMAC-authenticated `POST /github/events`, and subscription management require `X-Ovue-Secret: <OVUE_SECRET>` or `Authorization: Bearer <OVUE_SECRET>` (returns `401 Unauthorized` if missing or invalid). Subscription management requires the target-specific `X-Ovue-Subscription-Token` credential; the shared Ovue secret cannot manage subscriptions.
- `GET /health`: liveness check (`200 OK`).
- `GET /status/<conversation_id>`: authenticated status and latest reply lookup for local Antigravity. Codex returns `501` with `status_supported: false` and null status fields. Antigravity Remote Agents returns `501` with `status_supported: false`, null status fields, and `pending_inbox_count`.
- `GET /messages/<message_id>`: authenticated Antigravity queue state and original timestamp. The response omits message content.
- `POST /` or `POST /ovue`: authenticated dispatch:
  - **New conversation:** Omit `message.to` to start an Antigravity conversation in its configured default project. See [Starting a new conversation](#41-starting-a-new-conversation).
  - **Existing conversation(s):** Set `message.to` to a `@handle` or `conversation_id`, or `{ "roles": [...], "projects": [...], "conversations": [...], "exclude": { ... } }` to route via `roster.json`. For `antigravity-remote` recipients, Ovue persists the formatted message to disk and returns `delivery_state: "queued"` with a unique `message_id`.
- `GET /inbox/<recipient>`: authenticated read for a registered `antigravity-remote` recipient (accepts `@handle` or `conversation_id`). Returns pending messages in FIFO arrival order (`message_id`, UTC ISO `created_at`, and formatted `prompt`). Supports optional bounded long-poll `?wait=<seconds>` (capped at 30 seconds) that returns immediately when a message is queued.
- `POST /inbox/<recipient>/ack`: authenticated explicit acknowledgement for a registered `antigravity-remote` recipient. Accepts `{"message_ids": ["<uuid>", ...]}` (or `{"message_id": "<uuid>"}`) and idempotently removes acknowledged messages so subsequent reads do not return them.
- `POST /agents/register`: authenticated host-backed agent registration. Validates `role`, `harness` (`antigravity`, `codex`, or `antigravity-remote`), `conversation_id` (or `session_id`), and `project_id` or `workspace_path` (`workspace_path` is required for `codex`), delegates atomic name allocation to the host `register_me.py` lock and registry, returns idempotently (`200`, `already_registered: true`) on retries from the same session, and returns only the caller's own safe identity fields (`name`, `role`, `role_id`, `project`, `project_id`, `harness`, `conversation_id`, `role_doc`, `policies`).
- `POST /schedules`: create an authenticated draft schedule. The body uses `target` with the existing selector grammar, an opaque `prompt` string, positive integer `interval_seconds`, optional positive integer `max_runs`, and optional timezone-aware ISO 8601 `expires_at`.
- `GET /schedules` and `GET /schedules/<schedule_id>`: list or read schedules, including state, next run, successful run count, last attempt, and audit events.
- `PATCH /schedules/<schedule_id>`: update supplied schedule fields while the schedule is draft or paused. The prompt value is stored and delivered without trimming or interpreting it.
- `POST /schedules/<schedule_id>/activate`, `/pause`, `/resume`, and `/archive`: change schedule state. Activation starts the interval clock; it does not dispatch immediately.
- `POST /traffic-control/heartbeat`: refresh one agent's full open-task snapshot. Each task contains `task_id`, `state` (`active`, `blocked`, `ready_for_review`, `changes_requested`, `approved`, or `merged`), optional short `note`, and optional task-specific `subscribers` selector using the standard Ovue route grammar. Optional `debounce_seconds` and `cooldown_seconds` control transition dispatch. Same-state updates refresh `heartbeat_at` without dispatching.
- `GET /traffic-control/tasks?agent_id=<id>`: read the stored state and timestamps for one agent's tasks.
- `POST /github/events`: GitHub webhook receiver requiring `X-GitHub-Event`, `X-GitHub-Delivery`, and an `X-Hub-Signature-256` HMAC-SHA256 verified with `OVUE_GITHUB_WEBHOOK_SECRET`. It does not use or log the general Ovue secret. It accepts ready-for-review and closed/merged pull request events, submitted approved/changes-requested reviews, and explicitly configured required-check failures with conclusions `failure`, `error`, `timed_out`, `action_required`, or `startup_failure`. Unsupported or unmapped events are acknowledged without dispatch.
- `POST /subscriptions`: create or add a registered agent's source-agnostic subscriptions, with `target_agent`, `rate_limit` (`max_wakeups_per_10m`, `dedupe_window_seconds`), and a `subscriptions` array. A unique target-specific credential authenticates the request and must belong to `target_agent`.
- `GET /subscriptions?target_agent=<handle-or-id>` and `DELETE /subscriptions/<subscription_id>?target_agent=<handle-or-id>`: list or remove subscriptions for that registered target using its target-specific credential. A credential for another target returns `403 Forbidden`.
- `POST /events`: accept a normalized envelope (`source`, `provider`, `event_type`, `sender_domain`, `sender_verified`, `subject`, `resource_urls`, and UTC `occurred_at`) from a trusted source adapter. Unmatched events are acknowledged and dropped without delivery.

Each event subscription names its source, provider, event type, allowed sender domains, verified-sender requirement, subject filter, allowed resource URL prefix, strict `extract_only` ID patterns, and a fixed prompt. Raw body and raw subject flags must be false. The subject is used only for matching and is never interpolated into a prompt. Ovue dispatches the fixed prompt only after all filters pass, replacing declared placeholders only with IDs extracted from URLs under the allowed prefix and validated against a strict identifier pattern. Per-target limits suppress duplicates inside the configured dedupe window and cap successful wakeups over each rolling ten-minute window. Subscription and rate-limit state is stored in a private local JSON file; set `OVUE_EVENT_SUBSCRIPTIONS_PATH` to select its location.

Schedule states are `draft`, `active`, `paused`, `completed`, `expired`, and `archived`. A successful dispatch increments the run count. A failed delivery is recorded with its time and HTTP status but does not count as a successful run. Reaching `max_runs` completes the schedule. Reaching `expires_at` expires it. Completed and expired schedules can be archived; archived schedules are terminal. Each schedule is independent and survives service restarts. Scheduler events record actor, schedule, time, action, and bounded result data. Routine logs and event records do not include prompts or credentials. Selectors resolve against the current shared Ovue registry when each run is due.

Schedule state is stored in a private local JSON file. Set `OVUE_SCHEDULES_PATH` to choose another local storage location. No schedule data is sent to a client-specific service.

Traffic Control state and pending transition data are stored separately in a private local JSON file. Set `OVUE_TASK_STATUS_PATH` to choose another local storage location. The heartbeat is a batch snapshot sent at each agent turn end. Ovue persists state first, diffs state transitions in ordinary code, and sends actionable transitions through the existing Ovue selector and delivery path after the debounce and cooldown windows. Subscriber selectors are supplied by the caller at runtime; this repository contains no client subscriber configuration. Traffic Control complements Scheduler and does not change schedule behavior.

The GitHub Event Bridge routes each configured transition through Ovue's existing selector and delivery path. GitHub delivery IDs are persisted for seven days, and an event fingerprint for the same repository, pull request or check, transition, and route is debounced for the configured interval. Failed deliveries remain retryable. An overlapping request that matches a pending delivery ID or fingerprint receives a retryable `503` and is not recorded as delivered or debounced; after the pending send succeeds, a retry is deduplicated or debounced normally. The private local event ledger is stored at `OVUE_GITHUB_EVENT_STATE_PATH`.

Set `OVUE_GITHUB_WEBHOOK_SECRET` and `OVUE_GITHUB_EVENT_CONFIG` in host-local configuration outside this repository to enable the receiver. The configuration file maps repositories and event kinds to Ovue selectors; it can also name required checks and map normalized transitions to Traffic Control task updates. Example shape (replace the illustrative selectors and task fields in the private configuration):

```json
{
  "debounce_seconds": 5,
  "repositories": {
    "owner/repo": {
      "routes": {
        "pull_request.ready_for_review": "@reviewer",
        "pull_request.merged": {"roles": ["@tpm", "@cos"]},
        "review.changes_requested": "@author",
        "check.failed": "@dev"
      },
      "required_checks": ["CI"],
      "traffic_control": {
        "review.approved": [
          {"agent_id": "agent-id", "task": {"task_id": "TASK-ID", "state": "approved"}}
        ]
      }
    }
  }
}
```

Traffic Control mappings are optional. Each mapping uses the existing heartbeat task schema and is applied through the task-status store hook, so an unchanged state remains silent. This allows task state updates to work even when no Ovue subscriber route is configured for that event. Keep consumer repository names, subscriber selectors, task mappings, and the webhook secret in the private host configuration.

For agent messages, set `message.from` to the sender's registered `@handle` or session ID. Ovue looks up the sender's role in the shared registry. All three harnesses receive the same prompt, with labels such as the example shown here.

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

Antigravity chooses its configured default project. This can be the Ovue project. The request cannot select a different project or create a new Codex thread or Remote Agents conversation.

To reach an existing agent on any harness, provide a recipient in `message.to`. A `projects` selector filters registered agents and does not set the project for a new conversation.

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
- `OVUE_INBOX_DIR` (default `~/.gemini/config/ovue/inbox`), the host directory for durable `antigravity-remote` recipient inboxes
- `OVUE_SCHEDULES_PATH` (default private local Ovue schedule store)
- `OVUE_TASK_STATUS_PATH` (default private local Traffic Control state store)
- `OVUE_GITHUB_WEBHOOK_SECRET` (required to enable GitHub webhook authentication; keep outside the repository)
- `OVUE_GITHUB_EVENT_CONFIG` (private JSON repository and subscriber mapping file; no default)
- `OVUE_GITHUB_EVENT_STATE_PATH` (default private local webhook dedupe/debounce ledger)
- `OVUE_REGISTER_ME_PATH` (default `<directory of OVUE_ROSTER_PATH>/register_me.py`), the shared registration script delegated to by `POST /agents/register`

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

## 7. Antigravity Remote Agents setup

### 7.1 Verified transport findings

Host verification against Antigravity CLI `agy` v1.4.8 and the local desktop `agentapi` confirmed that neither CLI pushes prompts non-interactively into an existing Remote Agents cloud conversation:

- Running `agy --remote-agent --conversation=<cloud-conversation-uuid>` with `-p` or `--input-format stream-json` exits with status `2` and prints `error: --remote-agent does not support --print yet`.
- Running local desktop `agentapi send-message <cloud-conversation-uuid> -- "<prompt>"` exits with status `0` without delivering any message to the cloud conversation, and `GET /status/<cloud-conversation-uuid>` returns `404`.

Because the host cannot push directly into a cloud session, Ovue's `antigravity-remote` adapter stores formatted messages in a durable per-recipient disk inbox under `OVUE_INBOX_DIR` (default `~/.gemini/config/ovue/inbox`). Messages survive Ovue restarts, remain ordered FIFO, wake waiting long-poll readers immediately when `POST /ovue` queues a message, and stay pending until explicitly acknowledged.

### 7.2 Register the cloud session and configure outbound Network Secrets

For outbound requests from an Antigravity Remote Agents cloud session to your configured Ovue HTTPS endpoint (`OVUE_URL`):

- Configure a host-scoped Network Secret (named `OVUE_SECRET`, scoped strictly to your Ovue reverse-proxy hostname) in Antigravity Remote Agents under `Project Settings > Environment > Network secrets` or via `/credentials`.
- Send `Authorization: Bearer $OVUE_SECRET` on outbound HTTP requests so the cloud proxy injects the real secret only on requests to the allowed host and never exposes the raw token inside the cloud VM.
- Keep `OVUE_INBOX_DIR` in host-local runtime state outside any repository. Ovue creates inbox files with mode `0600`.

Register the cloud session directly from the cloud VM via `POST /agents/register` (no local `workspace_path` is required):

```bash
curl -fsS -X POST \
  -H "Authorization: Bearer $OVUE_SECRET" \
  -H "Content-Type: application/json" \
  -d '{"role": "@dev", "harness": "antigravity-remote", "conversation_id": "<cloud-conversation-uuid>", "project_id": "<project-uuid-or-handle>"}' \
  "$OVUE_URL/agents/register"
```

Ovue delegates allocation under the host `register_me.py` file lock so local, Codex, and cloud agents never clash and retired or archived names are never recycled (see [retiring names and expanding the pool](../../agents/README.md#71-retiring-names-and-expanding-the-pool)). The response returns only the caller's own safe identity fields (`name`, `role`, `role_id`, `project`, `project_id`, `harness`, `conversation_id`, `role_doc`, `policies`, `registered`, and `already_registered`) and omits secrets, host paths, full profiles, and other agents' session IDs. Retrying with the same `(harness, conversation_id, role, project_id)` returns HTTP `200` idempotently. You can also register on the host directly through the [identity skill](../../skills/identity/SKILL.md).

### 7.3 Receive and acknowledge messages

Set `OVUE_URL` to your configured Ovue HTTPS endpoint. Poll pending messages with an optional bounded long-poll (`?wait=<seconds>`, capped at 30 seconds):

```bash
curl -fsS -H "Authorization: Bearer $OVUE_SECRET" \
  "$OVUE_URL/inbox/@AgentHandle?wait=25"
```

After processing the returned messages, acknowledge their `message_id` values explicitly so subsequent reads do not return them again:

```bash
curl -fsS -X POST \
  -H "Authorization: Bearer $OVUE_SECRET" \
  -H "Content-Type: application/json" \
  -d '{"message_ids": ["<message-uuid>"]}' \
  "$OVUE_URL/inbox/@AgentHandle/ack"
```

Both `/inbox/<recipient>` and `/inbox/<recipient>/ack` accept either the registered `@handle` or the registered `conversation_id` UUID. Re-acknowledging an already acknowledged message UUID succeeds idempotently (`200`), while acknowledging a UUID that was never queued for that recipient returns `404` without mutating the inbox.

### 7.4 Troubleshoot

- `401 Unauthorized`: check that the cloud Network Secret is scoped to the exact Ovue HTTPS hostname and that the request sends `Authorization: Bearer $OVUE_SECRET` (or `X-Ovue-Secret`).
- `404 Unknown inbox recipient`: register the cloud session in the host's shared `roster.json` with `harness: "antigravity-remote"` and verify the `@handle` or UUID matches.
- `404 Unknown message_id for recipient`: the acknowledgement request included a valid UUID that was never queued for this recipient. Verify the `message_id` from `GET /inbox/<recipient>` before retrying.
- `404 Unknown role` or `Unknown project` on `POST /agents/register`: confirm the role exists in the host `roles.json` and the project exists in `OVUE_PROJECTS_DIR`.
- `409 Conflict`: for `/inbox`, the recipient is registered under `antigravity` or `codex` instead of `antigravity-remote`, or has an ambiguous or non-UUID `conversation_id`. For `POST /agents/register`, either the session ID is already registered under a different harness, role, project, or workspace, or no vacant names remain in `agent_names.md` (see [retiring names and expanding the pool](../../agents/README.md#71-retiring-names-and-expanding-the-pool)).
- `400 Bad Request`: for `/inbox`, check that `wait` is a single non-negative number (values greater than 30 are capped at 30) and that `message_ids` is a non-empty array of valid UUID strings. For `POST /agents/register`, check that `role`, `harness`, `conversation_id` (UUID for `codex` and `antigravity-remote`), and `project_id` or `workspace_path` (`workspace_path` required for `codex`) are valid.
- `503` on `POST /agents/register`: check that `OVUE_REGISTER_ME_PATH` (or `<roster-directory>/register_me.py`) and the host registry files exist and are readable by the Ovue OS user.
- `500` or `502` storage error: check that `OVUE_INBOX_DIR` is a writable directory owned by the Ovue OS user and that the per-recipient `.json` file is valid JSON. Ovue does not log prompt content or credentials on error.
- `GET /status/<conversation_id>` returns `501`: live cloud turn status and replies are not exposed through Ovue. Read `pending_inbox_count` from the `501` response or inspect the cloud session directly.

## 8. Implementation

See [Ovue architecture](ARCHITECTURE.md) for routing and process boundaries. New conversations still use the configured Antigravity default project. Automatic Codex session or Remote Agents conversation creation is outside this service's scope.

## 9. Local Antigravity Hub and CLI remote-control sessions

Hub sessions use the connection supplied to the Ovue sidecar. CLI remote-control
sessions can have a separate language server with a new address and temporary
key after every daemon restart. The CLI does not currently publish a discovery
file for idle sessions.

For Hub and CLI requests, Ovue resolves `localhost` to a numeric loopback
address before using credentials. It rejects non-loopback answers and uses the
same selected address for lookup and delivery. A local listener may use IPv4
or IPv6. If multiple addresses accept connections on the same port, configure
the intended numeric loopback address explicitly. Proxy settings are not passed
to the delivery subprocess.

Hub conversation metadata uses the Hub language-server HTTP endpoint. CLI
metadata uses `<cli_home>/bin/agentapi get-conversation-metadata <conversation_id>`
with that session's pinned loopback address and token in the child environment.
Ovue does not send CLI credentials to the Hub-only HTTP endpoint.

Install the current Ovue sidecar and `agents/register_me.py` together. When
`register_me.py` runs inside a CLI session's own tool shell, it refreshes that
session's private Ovue connection record. The identity result includes
`ovue_cli_runtime: "registered"` on success. Run identity recovery again after
a daemon restart. An idle session cannot refresh its record until it runs a
tool turn. Until then, Ovue reports a connection failure. Do not copy keys
between sessions or place them in prompts, configuration examples or logs.
The supported `/usr/local/bin/agy` wrapper is recognized when
`ANTIGRAVITY_APP_DATA_DIR` matches `OVUE_CLI_HOME` and
`ANTIGRAVITY_GEMINI_DIR` is empty. A mismatched wrapper or app-data path is
rejected before Ovue checks the session connection.

To register an already identified session from its own CLI tool shell, run

```bash
python3 ~/.gemini/config/sidecars/ovue/register_cli_runtime.py
```

The helper verifies the current session against the shared roster and the
runtime before marking that identity as CLI in the roster and writing a
user-owned, mode-0600 record in a mode-0700 directory. A missing record for a
CLI-marked identity fails closed. The helper uses the shared identity lock
and accepts `--agents-dir` and `--roster-path` for nondefault installations.
Pass the same paths used by identity recovery and Ovue's `OVUE_ROSTER_PATH`.
Ovue reloads it on each request. The helper does not allocate or change names or harnesses. A session routed
through a remote inbox must keep that route until its pending messages have
been handled. Changing an existing harness is outside this helper's scope.
If the sidecar is installed under another name, set
`OVUE_CLI_REGISTER_SCRIPT` to the installed helper path in the identity
environment. `OVUE_RUNTIME_DIR` and `OVUE_CLI_HOME` may override the private
record directory and CLI runtime home; the helper and Ovue must use the same
values. Keep the record directory outside repositories.

Verify by recovering the identity, checking `ovue_cli_runtime: "registered"`, then sending a
short message to the registered handle and confirming the recipient received
it. Check `GET /status/<conversation_id>` as well. After a daemon restart,
verify that the stale record fails, recover the identity from the resumed CLI
session, and repeat the check. Ovue never falls back to a different
conversation when a CLI record is invalid.

## 10. Antigravity queue operations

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
