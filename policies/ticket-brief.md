# Ticket brief

Author: Okon (Claude Agent) · Driver: Jonathan
Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: clarified how parent tickets and planned subtasks fit the focused-work rule.
Updated 14 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: make success criteria the single source of ticket scope.
Updated 14 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: define evidence-quality fields and complete issue-form requirements.

## 1. Purpose

### 1.1 One scope source

A ticket is the complete task brief. Its Success criteria state everything that must be true when the work is finished. Do not create a second scope list.

## 2. Ticket structure

### 2.1 Author and driver

For tickets created with the Workbench issue form, complete the first Author and driver field. Agent-authored tickets use the attribution form in [agent authorship](agent-authorship.md).

### 2.2 Why

Explain why the work is needed and what problem or opportunity it addresses.

### 2.3 Success criteria

Use stable IDs C1, C2, and so on. Each criterion states one observable, verifiable outcome and is part of the complete scope. Do not add a separate To do list or Done when section.

When a criterion gives a count or compares behavior with a baseline, name the exact immutable source revision and define what is counted. When it sets an architectural boundary, name the owning layer and the responsibilities that remain outside it. A reviewer must be able to check the criterion against its stated source without guessing.

### 2.4 Not in this ticket

State exclusions that could otherwise be mistaken for required scope, and link a separate ticket where one exists. If there are no exclusions, say so.

### 2.5 Needs

List required work or conditions that must be complete first. If there are none, say so.

## 3. Keeping the brief accurate

### 3.1 Corrections

Correct the ticket's main text when its scope or evidence is wrong. Do not leave a correction only in a comment.

### 3.2 Migrating open tickets

Before implementation starts on an existing open ticket, or before a pull request links it as scope, migrate its body to this structure. Preserve the intended outcome, replace legacy To do and Done when lists with the complete Success criteria (C1, C2, ...), move exclusions to Not in this ticket, and move prerequisites to Needs. Do not keep the legacy lists as a second scope source. Keep backlog tickets in their current planning state until they are selected; migrate them when they become active. A gate must reject a linked legacy ticket until its scope is migrated rather than silently treating its old lists as current criteria.

### 3.3 Splitting work

Split implementation into independent tickets with finishable outcomes. A parent ticket may group them and show their shared goal and dependencies, but it does not replace their briefs or become an active implementation ticket. Keep planned work in Backlog; only ready, actively implemented work counts as an open work topic.
