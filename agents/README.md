# Agent Roster & Name Pool

Author: Ovie (Antigravity Agent) · Driver: Jonathan

## 1. Purpose

Provides shared schemas, a reusable agent name pool, and an automated boot tool for multi-agent projects without committing live session IDs or runtime state into product repositories.

## 2. Files

- `roles.schema.json`: schema for defining reusable agent roles (`id`, `name`, `description`).
- `roster.schema.json`: schema for tracking active agent sessions (`name`, `conversation_id`, `role_id`, `project_id`).
- `profile.schema.json` & `profile.example.json`: per-agent identity and onboarding config.
- `boot.schema.json`: structured `{"boot": {"role": "...", "task": "..."}}` startup payload.
- `agent_names.md`: pool of 20 short (1-2 syllable) Nigerian names for claiming agent identities.
- `register_me.py`: CLI that claims the next free name, detects the workspace project, writes `profiles/<name>.json`, and registers the session in `roster.json`.
- `add_role.py`: CLI that adds a new role to `roles.schema.json` and appends `{id, name, description}` to `roles.json`.

## 3. Runtime Placement

Keep live `roles.json`, `roster.json`, `profiles/`, `register_me.py`, and `add_role.py` in a per-host runtime configuration directory (`~/.gemini/config/agents/`) outside product repositories.

## 4. Booting a New Agent

1. Open a new agent session in your target workspace and paste the `agents` Skill URL:
   `https://raw.githubusercontent.com/afroguy16/workbench/main/skills/agents/SKILL.md`
2. When the agent asks for the boot JSON, paste:
   ```json
   {
     "boot": {
       "role": "@dev",
       "task": "Optional: take ticket ..."
     }
   }
   ```
3. The agent runs `register_me.py`, reads its role doc and policies, and starts `task` (or waits if `task` is omitted).
