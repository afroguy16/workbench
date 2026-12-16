# Ovue Architecture

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented shared routing and Codex delivery.
Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented queued follow-ups.
Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented shared sender and audience labels.
Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented exclusion labels and sender validation.

## 1. Request flow

Ovue receives work from external callers and routes it to registered agent sessions on the host.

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
```

Fig. 1 · Request routing to registered sessions

## 2. Routing and registration

Ovue checks the shared secret before parsing protected requests. It reloads the roster, roles and projects on each request. Handles resolve to session IDs. Role and project filters intersect, explicit conversations are added, and exclusions and the sender are removed.

Before dispatch, Ovue renders the registered sender's handle and role, the original audience selectors and any exclusions using the same prompt for both harnesses. The sender is shown as excluded when selected by the route. Routing IDs stay internal. Missing or unregistered senders have no agent identity label. A registered sender with no resolvable role fails before delivery. External caller metadata is labelled separately. The shared secret does not independently authenticate a claimed sender.

The [registration script](../../agents/register_me.py) claims a name from the shared pool under a host-local lock. It writes the shared roster and the matching profile. Identity recovery reads both under the same lock. Entries without a harness use Antigravity. Unknown harnesses and ambiguous session IDs fail without falling back to another harness.

## 3. Delivery adapters

Antigravity delivery checks the conversation through its language server or local transcript directory and sends through `agentapi`. New conversations continue to use Antigravity's configured default project.

The Codex adapter reads the exact registered thread through a local app-server and checks its working directory. It then asks the Codex CLI to queue a follow-up with `--resume`. The local daemon handles the thread, including when another client already owns it. A local in-flight guard prevents simultaneous Ovue submissions to the same thread.

A successful response confirms queue acknowledgement. It does not confirm that the agent read or completed the message. A warning, timeout or unknown response leaves delivery uncertain. Ovue stops only its own helper processes and never retries automatically. Codex retains its normal approval controls.

## 4. Status and boundaries

Antigravity status uses conversation metadata and the local transcript. Codex status and latest reply are explicitly unsupported and return HTTP `501` with null fields. Ovue never reads Antigravity transcripts for a registered Codex thread.

One shared secret authorizes access to the host's registered agents. Restrict network access to the service and protect the secret. Codex authentication remains in the host's Codex credential store. Ovue does not log prompts or app-server messages. See [setup and troubleshooting](README.md#6-codex-receiver-setup) for runtime requirements and the opt-in verification procedure.

## 5. Boundary checks

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: added contract and boundary checks for the package migration.

The default Ovue suite checks HTTP framing and authentication and verifies the production import graph and access to runtime capabilities. The checks reject unknown modules, forbidden dependencies and cycles. They also exercise rejection with synthetic examples. The static checks support architectural review and do not provide a runtime security sandbox.

## 6. Registry storage

The registry store reads a fresh snapshot from disk on each request. Identity resolution, handle validation and harness selection live in the registry identity module. CI discovers both package unit tests and cross-module tests. The identity suite continues to run separately.

## 7. Messaging

Message models, request parsing, target selection and audience labels live in the messaging package. Rendering uses the original selectors and the same registry snapshot for both harnesses. Routing and payload tests run in the package suite, while mixed-harness tests remain in the cross-module suite.

## 8. Harness packages

Antigravity owns its command and conversation metadata access. Codex owns thread validation, JSON protocol handling, helper process lifecycle and queue acknowledgement handling in separate modules. Both return the shared delivery result. The opt-in check uses the same protocol client as the adapter.
