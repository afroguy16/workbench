# Ovue Architecture

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Ovue sits at the edge between the outside world and your agent team. External tools (GitHub, CI, cron, or an agent in another harness) cannot call into a running Antigravity session directly, so Ovue gives them one narrow door to knock on.

## 1. The Big Picture

Every request crosses a clear line: untrusted traffic stops at your reverse proxy and Ovue's secret check, while everything behind that line is local to the host.

```mermaid
flowchart LR
    caller["Outside Caller<br/>(CI, GitHub, Postman, another harness)"] -->|HTTPS| proxy["Reverse Proxy / Tunnel"]
    proxy -->|HTTP localhost or bridge| http["Ovue HTTP Server"]
    http --> auth{"Secret Check<br/>X-Ovue-Secret"}
    auth -->|401| reject["Reject"]
    auth -->|ok| parse["Parse Message & Resolve @handles"]
    parse --> route["Pick Targets<br/>(roles AND projects + conversations - exclude)"]
    route --> check{"Conversation Exists?"}
    check -->|no| miss["404 Not Found"]
    check -->|yes| send["Send via agentapi"]
```

Fig. 1 · How an outside request gets checked, resolved, and delivered

## 2. How a Message Moves Through Ovue

When a `POST /ovue` request arrives, Ovue refuses to guess or cache stale state:

1. **Fail-closed auth:** If `OVUE_SECRET` is not set, Ovue refuses every protected request (`500`) instead of leaving an open endpoint. Otherwise it compares `X-Ovue-Secret` (or `Authorization: Bearer`) in constant time.
2. **Fresh registry on every call:** Ovue reads the active agent roster, role definitions, and project registry directly from disk on each request. Adding or removing an agent takes effect immediately without restarting the sidecar.
3. **Resolving handles:** Short names such as `@dev`, `@po`, or `@titi` are mapped to their UUIDs at request time. Unknown handles fail early with `400` instead of silently falling back to a new conversation.
4. **Existence check before sending:** Before calling `agentapi send-message`, Ovue checks whether the target conversation still exists (via `ConversationService`, or the local transcript directory if `ConversationService` is unavailable). Deleted sessions return `404` immediately instead of queuing a dead event.

## 3. How Target Filtering Works

Ovue treats `message.to` as simple set math so callers do not have to hardcode session IDs:

- **Starting point:** If `roles` or `projects` are given, Ovue selects active agents in the roster that match **both** filters (`roles` AND `projects`). Any explicit `conversations` are added alongside them, deduplicated by `conversation_id`.
- **Exclusions:** Anything in `exclude.conversations`, `exclude.roles`, or `exclude.projects` is removed from that set. Ovue also removes `message.from` automatically so an agent broadcasting to its own role never messages itself.
- **New conversations:** If `message.to` is omitted, Ovue skips the roster lookup and starts a fresh conversation.

## 4. Known Limits and Loopholes

Writing the boundaries down makes the current gaps obvious:

- **One shared key:** Anyone holding `OVUE_SECRET` can reach any agent or conversation on that host. There are no per-caller permissions yet while Ovue is single-owner.
- **Single default project for new conversations:** `agentapi new-conversation` pins new sessions to the default `projectId` configured for Ovue. Structured `target` creation for arbitrary projects is planned in WB-028 on [the Workbench board](https://github.com/users/afroguy16/projects/4).
- **Antigravity-only delivery:** Delivery is tied to Antigravity's `agentapi` CLI and `ConversationService`. Pluggable adapters for other harnesses (such as OpenCode) are planned in WB-026 on [the Workbench board](https://github.com/users/afroguy16/projects/4).
- **No retry queue:** Calls to `agentapi` are fire-and-forget with a 30-second timeout. If a call times out, the caller gets a `502` and Ovue does not retry in the background.
