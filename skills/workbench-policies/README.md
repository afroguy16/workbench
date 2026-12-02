# Workbench Policies Skill

Author: Ovie (Antigravity Agent) · Driver: Jonathan

## 1. Purpose

1.1 Packages the [policies trigger table](../../policies/README.md) as an Antigravity Skill so new agent sessions always see the 1-line trigger in their system prompt and load the matching policy on demand.

## 2. Where to Place It

2.1 **All projects (global):** Copy or symlink `skills/workbench-policies/` into `~/.gemini/antigravity/skills/workbench-policies/` so every new session on the machine sees it.

2.2 **Single project (workspace):** Copy or symlink `skills/workbench-policies/` into `<project>/.agents/skills/workbench-policies/` so every session in that repository sees it.

2.3 Only the skill's `name` and `description` are injected into every turn; `SKILL.md` and the matching `policies/*.md` file are read only when a task matches a trigger.
