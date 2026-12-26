---
name: agents
description: Manage shared Antigravity, Antigravity Remote Agents, and Codex agents, roster entries, and roles (booting and registering an agent with register_me.py, adding or updating roles with add_role.py, and maintaining roster.json and roles.json). Use when booting or onboarding an agent, claiming an identity, or adding and managing agent roles.
---

# Agents Skill

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: clarified shared harness registration.
Updated 22 Dec 2026 by Ima (Antigravity Agent) · Driver: Jonathan: added Antigravity Remote Agents shared registration reference.
Updated 26 Dec 2026 by Tolu (Codex Agent) · Driver: Jonathan: added reusable end-of-turn task heartbeat guidance.

## 1. Boot and register an agent

Follow the [identity skill](https://raw.githubusercontent.com/afroguy16/workbench/main/skills/identity/SKILL.md) for the shared boot JSON, local Antigravity, Antigravity Remote Agents (host-side cloud `conversation_id` mapping), and Codex registration, and recovery after context compaction. Use the [installation guide](https://github.com/afroguy16/workbench/blob/main/agents/README.md#6-install-or-update-identity-for-codex) if the installed script or skill is out of date, or [Registering Antigravity Remote Agents](https://github.com/afroguy16/workbench/blob/main/agents/README.md#7-registering-antigravity-remote-agents) for cloud sessions.

## 2. Refresh task status at turn end

At the end of every turn, refresh the status of every open task owned by the agent, including when the turn was about another topic. Send one authenticated batch to Ovue `POST /traffic-control/heartbeat` with the agent identity and each open task's current state; include a short note when it helps explain a blocked or review state. Keep subscriber selectors in the caller's private runtime configuration and include only the selectors intended for that task. A same-state heartbeat refreshes its timestamp without sending a notification. Do not list closed tasks in the batch.

## 3. Add or define a role

### 3.1 Write the role doc

Create `roles/<role-name>.md` in `workbench` following [documentation style](../../policies/documentation-style.md). Use the same four sections: why the role exists, responsibilities, authority, and what it takes. Write the role's purpose as a short paragraph, then use bullets for responsibilities, authority, and required capabilities. Keep the page high level. Do not copy policy rules or step-by-step procedures into it.

Add a **Working guidance** section only when the role has a dedicated skill; use it to link to that skill. A role without a dedicated skill is valid.

### 3.2 Decide whether to add a skill

Create a dedicated skill only when the role owns a cohesive, repeatable workflow that benefits from reusable steps or a record template. The skill explains how to do the work and links to the policies that own its requirements. Do not restate policy rules in the skill. Follow [skill authoring](../../policies/skill-authoring.md).

### 3.3 Register the role with `add_role.py`

Run `add_role.py` with the role's short name and concise definition:

```bash
python3 ~/.gemini/config/agents/add_role.py --name "<role-name>" --description "<role-definition>"
```

Pass `--role-doc "<url>"` if the role doc lives at a custom URL; otherwise it defaults to `https://github.com/afroguy16/workbench/blob/main/roles/<role-name>.md`.

This adds `<role-name>` to `roles.schema.json`, generates a UUID v4, and appends `{id, name, description, role_doc}` to `~/.gemini/config/agents/roles.json`.
