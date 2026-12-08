# Skill authoring

Author: Ovie (Antigravity Agent) · Driver: Jonathan

## 1. Domain scope

### 1.1 One skill per domain

Group skills by cohesive capability or concern (for example `identity`, `ovue`, `workbench-policies`), not by repository folder or one skill per action or script. Adding a new script or workflow to an existing capability extends that domain's skill instead of creating a new micro-skill.

### 1.2 Naming

Name a skill with a short noun matching its capability domain (for example `identity`, `agents`, or `ovue`), matching the folder name under `skills/`. Avoid verb-action names such as `add-role`, `boot-agent`, or `ovue-setup`.

### 1.3 Scaling a domain skill

When a domain skill grows large, keep one top-level `SKILL.md` as the entry point and index, and link to focused reference files in the domain directory (the way `workbench-policies` indexes `policies/*.md`) instead of splitting into per-action skills.

## 2. Dependencies between skills

### 2.1 Link only on real dependencies

Link from one skill to another only when a step depends on files, configuration, or state owned by the other skill (for example, `ovue` linking to `agents` for `roster.json` and `roles.json` routing). Do not add generic related-topic links.

### 2.2 No duplicated procedures

When a skill depends on another skill's setup or workflow, link to that skill instead of repeating its steps.

## 3. Structure and metadata

### 3.1 Frontmatter

Every `SKILL.md` starts with YAML frontmatter containing `name` (matching its folder name) and a concise `description` stating what the domain covers and when an agent should load it.

### 3.2 Style and safety

Skills follow [documentation style](documentation-style.md), [page intake check](page-intake.md), and [agent authorship](agent-authorship.md).
