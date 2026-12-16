# Agent Roster & Name Pool

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented shared harness registration and recovery.

## 1. Purpose

Provides shared schemas, a reusable agent name pool, and an automated boot tool for multi-agent projects without committing live session IDs or runtime state into product repositories.

## 2. Files

- `roles.schema.json`: schema for defining reusable agent roles (`id`, `name`, `description`).
- `roster.schema.json`: schema for tracking active agent sessions (`name`, `conversation_id`, `harness`, `role_id`, `project_id`).
- `profile.schema.json` & `profile.example.json`: per-agent identity and onboarding config.
- `boot.schema.json`: structured `{"boot": {"role": "...", "task": "..."}}` startup payload.
- `agent_names.md`: pool of 20 short (1-2 syllable) Nigerian names for claiming agent identities.
- `register_me.py`: CLI that claims the next free name, detects the workspace project, recovers existing identities with `--recover`, writes `profiles/<name>.json`, and registers the session in `roster.json`.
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

## 5. Shared harness identities

Registration uses the same name pool, role and project registries, profile format and lock for both harnesses. New entries include `harness` and `conversation_id`, which holds the Codex thread UUID for Codex agents. Existing entries without `harness` remain Antigravity entries. Codex entries also record the absolute `workspace_path` used to verify delivery.

The [identity skill](../skills/identity/SKILL.md) owns the boot and recovery commands. Set `--agents-dir` and `--projects-dir` when using a runtime directory outside the defaults. Keep live roster and profile files outside the repository. Registration claims a name under the shared lock and replaces each file atomically. Keep a backup of runtime state for recovery after a host failure.
