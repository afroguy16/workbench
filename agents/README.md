# Agent Roster & Name Pool

Author: Ovie (Antigravity Agent) · Driver: Jonathan

## 1. Purpose

1.1 Provides shared schemas and a reusable agent name pool for multi-agent projects without committing live session IDs or runtime state into product repositories.

## 2. Files

2.1 [`roles.schema.json`](roles.schema.json): schema for defining reusable agent roles (`id`, `name`, `description`).

2.2 [`roster.schema.json`](roster.schema.json): schema for tracking active agent sessions (`name`, `conversation_id`, `role_id`, `project_id`).

2.3 [`agent_names.md`](agent_names.md): pool of 20 short (1–2 syllable) Nigerian names for claiming agent identities.

## 3. Runtime Placement

3.1 Keep live `roles.json` and `roster.json` in a per-host runtime configuration directory outside product repositories.
