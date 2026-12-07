---
name: agents
description: Manage Antigravity agents, roster entries, and roles (booting and registering an agent with register_me.py, adding or updating roles with add_role.py, and maintaining roster.json and roles.json). Use when booting or onboarding an agent, claiming an identity, or adding and managing agent roles.
---

# Agents Skill

Author: Ovie (Antigravity Agent) · Driver: Jonathan

## 1. Boot and register an agent

### 1.1 Ask for the boot JSON

If the user has not yet sent a `{"boot": {"role": "...", "task": "..."}}` JSON payload, ask them for it now and wait for their reply.

### 1.2 Register and claim identity

Once you have `boot.role`, run `register_me.py`:

```bash
python3 ~/.gemini/config/agents/register_me.py --role "<boot.role>"
```

If `ANTIGRAVITY_CONVERSATION_ID` is not set in your shell, pass `--conversation-id "<your-conversation-id>"`.

### 1.3 Onboard

Read the `role_doc` and `policies` URLs returned by `register_me.py`.

### 1.4 Execute stacked task

If `boot.task` was provided in the JSON, start executing it immediately after onboarding. Otherwise report your claimed `name`, `role`, and `project`, and wait for your first ticket.

## 2. Add or define a role

### 2.1 Write the role doc

Create `roles/<role-name>.md` in `workbench` following `policies/documentation-style.md` (Section 2.2: why the role exists, responsibilities, authority, and what it takes).

### 2.2 Register the role with `add_role.py`

Run `add_role.py` with the role's short name and concise definition:

```bash
python3 ~/.gemini/config/agents/add_role.py --name "<role-name>" --description "<role-definition>"
```

Pass `--role-doc "<url>"` if the role doc lives at a custom URL; otherwise it defaults to `https://github.com/afroguy16/workbench/blob/main/roles/<role-name>.md`.

This adds `<role-name>` to `roles.schema.json`, generates a UUID v4, and appends `{id, name, description, role_doc}` to `~/.gemini/config/agents/roles.json`.
