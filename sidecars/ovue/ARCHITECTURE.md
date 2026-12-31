# Ovue Architecture

Updated 25 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented persistent client-independent schedules.

Updated 23 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: documented per-session CLI routing.

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented shared routing and Codex delivery.
Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented queued follow-ups.
Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented shared sender and audience labels.
Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented exclusion labels and sender validation.
Updated 22 Dec 2026 by Ima (Antigravity Agent) · Driver: Jonathan: documented Antigravity Remote Agents durable inbox adapter, long-poll endpoints, and status contract.
Updated 22 Dec 2026 by Ima (Antigravity Agent) · Driver: Jonathan: documented authenticated POST /agents/register delegation to host register_me.py.
Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented package boundaries, test discovery and rollback.
Updated 17 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented message timestamps and Antigravity queue recovery.

## 1. Request flow

Ovue receives work from external callers and routes it to registered agent sessions on the host or to durable per-recipient inboxes for cloud sessions.

```mermaid
flowchart LR
    caller["Outside caller"] -->|HTTPS| proxy["Reverse proxy or tunnel"]
    proxy -->|HTTP| http["Ovue HTTP server"]
    http --> auth{"Shared secret check"}
    auth -->|denied| reject["Reject"]
    auth -->|allowed| route["Resolve handles and select targets"]
    route --> roster["Shared roster"]
    roster --> dispatch["Dispatch by harness"]
    dispatch -->|Antigravity| ag["ConversationService and agentapi"]
    dispatch -->|Codex| cx["Local Codex queue"]
    dispatch -->|Antigravity Remote| ar["Durable per-recipient inbox"]
    cloud["Cloud agent"] -->|GET /inbox and POST /ack| proxy
```

Fig. 1 · Request routing to registered sessions

## 2. Routing and registration

Ovue checks the shared secret before parsing protected requests. It reloads the roster, roles and projects on each request. Handles resolve to session IDs. Role and project filters intersect, explicit conversations are added, and exclusions and the sender are removed.

Before dispatch, Ovue renders the registered sender's handle and role, the original audience selectors and any exclusions using the same prompt for all three harnesses. The sender is shown as excluded when selected by the route. Routing IDs stay internal. Missing or unregistered senders have no agent identity label. A registered sender with no resolvable role fails before delivery. External caller metadata is labelled separately. The shared secret does not independently authenticate a claimed sender.

The [registration script](../../agents/register_me.py) claims a name from the shared pool under a host-local lock, skipping active, retired, and archived identities so names are never recycled. It writes the shared roster and the matching profile. Identity recovery reads both under the same lock. Authenticated `POST /agents/register` requests validate caller inputs and delegate atomically to the host `register_me.py` with `--idempotent`, returning only the caller's own safe identity fields without exposing secrets, host paths, full profiles, or other agents' session IDs. Entries without a harness use Antigravity. Unknown harnesses and ambiguous session IDs fail without falling back to another harness.

## 3. Delivery adapters

Antigravity delivery checks the conversation through its language server or local transcript directory and sends through `agentapi`. The Hub supplies its connection to the sidecar. CLI sessions register their own connection from the session's tool environment in a private host-local record. Ovue resolves that record for both status and delivery on each request. After a CLI daemon restart, the session must refresh the record from its next tool turn; stale records fail without routing to another runtime. New conversations continue to use Antigravity's configured default project.

The Codex adapter reads the exact registered thread through a local app-server and checks its working directory. It then asks the Codex CLI to queue a follow-up with `--resume`. The local daemon handles the thread, including when another client already owns it. A local in-flight guard prevents simultaneous Ovue submissions to the same thread.

A successful Codex response confirms queue acknowledgement. It does not confirm that the agent read or completed the message. A warning, timeout or unknown response leaves delivery uncertain. Ovue stops only its own helper processes and never retries automatically. Codex retains its normal approval controls.

The Antigravity Remote Agents adapter (`harness: "antigravity-remote"`) writes each formatted prompt atomically under lock into a per-recipient JSON inbox under `OVUE_INBOX_DIR` (mode `0600`) and returns `delivery_state: "queued"` with a unique `message_id`. Messages persist across Ovue restarts in FIFO arrival order. Cloud agents poll `GET /inbox/<recipient>` (with optional bounded `?wait=<seconds>` up to 30 seconds, handled on `ThreadingHTTPServer` worker threads so concurrent `POST /ovue` calls wake waiting readers immediately without blocking other requests) and remove processed messages idempotently with `POST /inbox/<recipient>/ack`.

## 4. Reusable schedules

The authenticated schedule API stores a list of independent schedules in a private local JSON store. Clients can create a draft, list and read schedules, edit draft or paused schedules, activate, pause, resume, and archive them. Each schedule retains an existing Ovue selector as `target`, the complete prompt string, a recurring interval in seconds, optional successful-run limit, optional expiry timestamp, lifecycle state, next run, attempt history, and audit events. The scheduler parses only the selector and timing fields. It passes the prompt unchanged to the existing Ovue dispatch path.

Lifecycle transitions are `draft -> active -> paused -> active`, with `draft` or `paused` also able to move to `archived`. An active schedule becomes `completed` after its successful-run limit, or `expired` when its expiry is reached. Completed and expired schedules can be archived. Archived schedules are terminal. Activation schedules the first attempt one interval later. A failed delivery records the attempt and does not increase the successful-run count. Pausing waits for any in-flight delivery to finish and record its result before setting the schedule to `paused`.

Every create, edit, transition, and dispatch event records the actor, schedule ID, timestamp, action, and a bounded result. Dispatch events record a status code and success/failure category, not response details. Prompts and credentials are excluded from routine logs and events. State is written atomically so schedules and lifecycle history survive service restarts. The worker resolves current selector handles against the shared Ovue registry at dispatch time, then calls the same delivery function used by immediate messages. No client app or platform service owns the schedule logic.

## 5. Status and boundaries

## 5.1 Event subscriptions

The source-agnostic event router is a separate module with no provider adapter
dependency. Authenticated HTTP endpoints manage subscriptions and accept
normalized event envelopes. The router defaults to dropping events, checks
sender domain and verification, event identity, subject filter, and resource
URL prefix, then dispatches one fixed prompt per matching target. Only
strictly validated IDs extracted from allowed resource URLs can fill prompt
placeholders. Subscription definitions and per-target dedupe/rate history use
the private local event store. Provider-specific authentication and
normalization stay in adapters outside this package.

Antigravity status uses conversation metadata and the local transcript. Codex status and latest reply are explicitly unsupported and return HTTP `501` with null fields. Antigravity Remote Agents status and latest reply are likewise unsupported and return HTTP `501` with null fields plus `pending_inbox_count`. Ovue never reads local Antigravity transcripts for a registered Codex or Antigravity Remote Agents session.

One shared secret authorizes access to the host's registered agents and remote inboxes (`X-Ovue-Secret` or `Authorization: Bearer`). Cloud senders should configure `OVUE_SECRET` as a host-scoped Network Secret and send `Authorization: Bearer $OVUE_SECRET` so the raw secret never enters the cloud environment. Restrict network access to the service and protect the secret. Codex authentication remains in the host's Codex credential store. Ovue does not log prompts or app-server messages. See [Codex receiver setup](README.md#6-codex-receiver-setup) and [Antigravity Remote Agents setup](README.md#7-antigravity-remote-agents-setup) for runtime requirements and troubleshooting.

Subscription management uses a separate `OVUE_SUBSCRIPTION_TOKENS` map keyed by registered target ID. Each value is a unique private credential sent in `X-Ovue-Subscription-Token`. Ovue resolves the requested target through the current roster and compares it with the credential owner before allowing subscription creation, listing, or deletion. The shared Ovue secret does not authorize these operations, and a credential for another target is denied.

## 6. Package boundaries

The service entry point imports `ovue.http`. Each package owns its unit tests in its
`tests/` directory. Cross-module tests and the opt-in live check remain in
`sidecars/ovue/tests/`.

| Package | Responsibility |
| --- | --- |
| `http/` | HTTP methods, request limits, authentication and responses |
| `event_subscriptions.py` | Normalized event validation, subscription matching, safe prompt construction, persistence, dedupe and per-target wakeup limits |
| `registry/store.py` | Read a fresh snapshot of the roster, roles and projects |
| `registry/identity.py` | Validate IDs, resolve handles and select the registered harness |
| `messaging/` | Message types, parsing, target selection and audience labels |
| `delivery/` | Select adapters, aggregate delivery results, orchestrate remote inbox reads/acks and choose status handling |
| `harnesses/antigravity/` | Run agentapi and read Antigravity conversation metadata |
| `harnesses/codex/` | Validate the thread and workspace, frame protocol messages, manage helper processes and interpret queue acknowledgements |
| `harnesses/result.py` | Shared delivery result without a dependency between harnesses |

HTTP calls the store, message parser and delivery layer. Messaging uses registry
identities without reading files. Delivery resolves targets and selects harnesses using the registry.
Neither harness imports delivery or the other harness. The Codex adapter uses
separate protocol, process and queue modules.

## 7. Boundary checks and test discovery

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: added contract and boundary checks for the package migration.

The cross-module [boundary tests](tests/test_boundaries.py) resolve direct imports
and check them against the module allowlist. They reject unknown modules,
forbidden dependencies and cycles. They also check access to subprocesses,
files, environment settings and network APIs. Only the owning modules may use
those capabilities. The checks are static and do not provide a runtime security
sandbox. Review indirect calls when changing a capability.

The [Ovue workflow](../../.github/workflows/ovue-tests.yml) runs both discovery
commands from `sidecars/ovue`.

```bash
python3 -m unittest discover -s ovue -t . -p 'test_*.py' -v
python3 -m unittest discover -s tests -t . -p 'test_*.py' -v
```

Package and test directories contain `__init__.py` so discovery reaches nested
harness tests. A discovery test checks that the nested harness and cross-module
tests are found. The workflow also runs the shared identity suite. The live
`e2e_codex.py` check remains opt-in as described in the
[setup guide](README.md#61-verify-delivery).

## 8. Migration and rollback

The migration separates contract checks, registry storage, messaging, harnesses,
and HTTP and delivery in that order. Each slice keeps the existing HTTP and
routing behavior. Revert dependent slices in reverse order and run both suites
after each revert. When the slices are squash-merged together, retain the
original PR commits so a rollback branch can apply the reverse patch for the
relevant slice with `git revert --no-commit <slice-commit>`. Review the resulting
diff and submit the rollback through a PR.

## 8. Message time and Antigravity queue

Ovue records a UTC timestamp when it parses a message. The `Sent` label
retains that time for both harnesses, including after a delay. It records
Ovue's acceptance time and does not claim that the recipient has read it.

Antigravity deliveries enter a private SQLite queue. One worker owns the queue
file using a host-local file lock. It processes the oldest pending entry for
each recipient and checks the Antigravity conversation state before sending.
Only an explicit `RUN_STATE_IDLE` permits a send. Busy, missing and unknown
states leave the entry pending. The worker checks again after claiming the
entry. The status check and `agentapi send-message` are separate operations,
so another turn can start between them. The interface provides no documented
atomic queue option. Ovue cannot guarantee that a send never steers a new turn.

A successful command marks the entry delivered, meaning the command
acknowledged it. It does not confirm that the agent read or completed it.
A failed or ambiguous command marks the entry uncertain. An uncertain entry
blocks later entries for the same recipient. On restart, entries left in
`sending` become uncertain. An operator must resolve them before the
recipient's queue continues. Ovue does not retry them automatically.

The installed `agy agentapi send-message --help` in the development environment
listed a title option and no queue option. The [Google sidecar documentation](https://antigravity.google/docs/sidecars/)
also documents sending without a queue option. A live disposable Antigravity
session was unavailable because this host lacked the language-server context.
The effect of the app's queue setting on `agentapi` remains unverified.
The automated tests use simulated metadata and sends.
