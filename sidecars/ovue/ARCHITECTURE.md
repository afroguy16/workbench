# Ovue Architecture

Author: Ovie (Antigravity Agent) · Driver: Jonathan

## 1. Trust and Security Boundary

1.1 Ovue binds to localhost (`127.0.0.1:8787`) or a private bridge IP and relies on an external reverse proxy or tunnel to terminate HTTPS.

1.2 Every request except `GET /health` is authenticated in constant time (`ovue/auth.py`) using `X-Ovue-Secret` or `Authorization: Bearer`. An unset `OVUE_SECRET` fails closed (`500`).

1.3 **Current tradeoff:** One shared secret grants dispatch access to any agent or conversation reachable by that Ovue instance (there are no per-caller ACLs while single-owner).

## 2. Request Pipeline

2.1 Every `POST /` or `POST /ovue` request flows through single-purpose modules in order:

```text
http.py -> auth.py -> registry.py -> payload.py -> routing.py -> dispatch.py -> agentapi.py / conversations.py
```

2.2 `ovue/registry.py` reads `roster.json`, `roles.json`, and `projects/*.json` fresh on each request so roster edits take effect immediately without restarting Ovue.

2.3 `ovue/dispatch.py` coordinates delivery: if `message.route` is `None`, it starts a new conversation; otherwise it resolves targets and verifies each target conversation exists (`ovue/conversations.py`) before calling `ovue/agentapi.py`.

## 3. Routing Rules (Set Math)

3.1 Target selection (`ovue/routing.py`) follows:
- **Match:** Agents in `roster.json` matching `roles` **AND** `projects` (when both are given), plus any explicit `conversations` (even if not listed in `roster.json`).
- **Exclude:** Subtract any match in `exclude.conversations`, `exclude.roles`, `exclude.projects`, plus `message.from` so a caller never pings itself.
- **Zero matches:** Returns `404` (`No matching active agents`) without invoking `agentapi`.

## 4. Current Design Limits

4.1 **Single default `projectId` for `new-conversation`:** `agentapi new-conversation` pins new sessions to the `projectId` configured for Ovue in `config.json` (multi-project creation is tracked in WB-028 on [the Workbench board](https://github.com/users/afroguy16/projects/4)).

4.2 **Antigravity-only dispatch:** Delivery depends on Antigravity's `agentapi` CLI and `ConversationService` (pluggable harness adapters such as OpenCode are tracked in WB-026 on [the Workbench board](https://github.com/users/afroguy16/projects/4)).

4.3 **Fire-and-forget delivery:** Subprocess calls to `agentapi` use a 30-second timeout with no retry queue or delivery persistence.

4.4 **Transcript fallback for `/status/<id>`:** When `ConversationService` environment variables are unavailable, `ovue/conversations.py` falls back to reading local `transcript.jsonl` files directly.
