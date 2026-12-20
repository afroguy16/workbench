# Agent Factory Architecture

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: added Codex to the delivery flow.
Updated 19 Dec 2026 by Dapo (Antigravity Agent) · Driver: Jonathan: added forward link to the reusable isolated self-hosted runner kit.

## 1. Overview

1.1 `workbench` provides the shared building blocks for running a multi-agent software team:
- **Roles & Roster ([`agents/`](../agents/README.md)):** Defines reusable role schemas (`roles.schema.json`), active session schemas (`roster.schema.json`), and a short-name pool (`agent_names.md`).
- **Just-in-time Policies & Skills ([`policies/`](../policies/README.md), [`skills/`](../skills/workbench-policies/README.md)):** Keeps per-turn prompt overhead small while loading the exact rule right before an agent acts.
- **Ovue ([`sidecars/ovue/`](../sidecars/ovue/README.md)):** The HTTP front door for external callers (GitHub, CI, Postman, cron) that have no internal access to agent sessions.
- **Isolated Self-Hosted Runners ([`docs/self-hosted-runners.md`](self-hosted-runners.md), [`runners/self-hosted/`](../runners/self-hosted/README.md), [`skills/self-hosted-runners/`](../skills/self-hosted-runners/SKILL.md)):** Reusable, disposable, repository-restricted GitHub Actions runner kit and domain skill for eligible read-only CI and review checks.

## 2. Request Flow

```mermaid
flowchart LR
    ext["External caller<br/>(GitHub, CI, Postman)"] -->|HTTPS| edge["Reverse proxy"]
    edge --> http["http.py"]
    http --> auth["auth.py"]
    http --> payload["payload.py"]
    payload --> registry["registry.py<br/>(@handles)"]
    registry --> routing["routing.py<br/>(roles / projects / exclude)"]
    routing --> dispatch["dispatch.py"]
    dispatch --> agentapi["agentapi.py"]
    dispatch --> codex["codex.py<br/>(app-server)"]
    codex --> agents["Active agents<br/>(roster.json)"]
    agentapi --> agents
    agents -->|"internal messages"| agents
    http --> conv["conversations.py<br/>(status and latest reply)"]
```

Fig. 1 · External ingress through Ovue into the agent team

## 3. Separation of Concerns

3.1 **External vs. internal messaging:** External callers enter through Ovue. Agents already inside the platform communicate with each other directly through internal agent messaging, not through Ovue.

3.2 **Shared templates vs. runtime state:** Schemas, policies, skills, and Ovue source live in `workbench`. Live session IDs (`roster.json`, `roles.json`) and secrets live only in per-host configuration outside product repositories.
