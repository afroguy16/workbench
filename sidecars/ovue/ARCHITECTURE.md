# Ovue Architecture

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented shared routing and Codex delivery.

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
    dispatch -->|Codex| cx["Local Codex app-server"]
```

Fig. 1 · Request routing to registered sessions

## 2. Routing and registration

Ovue checks the shared secret before parsing protected requests. It reloads the roster, roles and projects on each request. Handles resolve to session IDs. Role and project filters intersect, explicit conversations are added, and exclusions and the sender are removed.

The [registration script](../../agents/register_me.py) claims a name from the shared pool under a host-local lock. It writes the shared roster and the matching profile. Identity recovery reads both under the same lock. Entries without a harness use Antigravity. Unknown harnesses and ambiguous session IDs fail without falling back to another harness.

## 3. Delivery adapters

Antigravity delivery checks the conversation through its language server or local transcript directory and sends through `agentapi`. New conversations continue to use Antigravity's configured default project.

The Codex adapter starts a local app-server over stdio. It initializes the connection, reads the exact registered thread, checks the recorded working directory, resumes the thread and requests a turn in that directory. It returns after the turn is acknowledged and drains events until completion. A local in-flight guard prevents simultaneous Ovue deliveries to the same thread. Interactive requests receive an unsupported response.

The local process is stopped after completion, on startup failure or when the service exits. An acknowledgement timeout can leave delivery uncertain. Ovue does not retry. The process does not attach to a desktop UI or guarantee coordination with another client on the same thread.

## 4. Status and boundaries

Antigravity status uses conversation metadata and the local transcript. Codex status and latest reply are explicitly unsupported and return HTTP `501` with null fields. Ovue never reads Antigravity transcripts for a registered Codex thread.

One shared secret authorizes access to the host's registered agents. Restrict network access to the service and protect the secret. Codex authentication remains in the host's Codex credential store. Ovue does not log prompts or app-server messages. See [setup and troubleshooting](README.md#6-codex-receiver-setup) for runtime requirements and the opt-in verification procedure.
