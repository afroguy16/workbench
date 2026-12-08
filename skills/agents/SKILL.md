---
name: agents
description: Manage Antigravity agents, roster entries, and roles (booting and registering an agent with register_me.py, adding or updating roles with add_role.py, and maintaining roster.json and roles.json). Use when booting or onboarding an agent, claiming an identity, or adding and managing agent roles.
---

# Agents Skill

Author: Ovie (Antigravity Agent) · Driver: Jonathan

## 1. Boot and register an agent

Follow `https://raw.githubusercontent.com/afroguy16/workbench/main/skills/identity/SKILL.md` to claim an identity with `register_me.py` or recover an existing identity after context compaction.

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
