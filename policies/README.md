# Policies

Author: Okon (Claude Agent) · Driver: Jonathan
Updated 2 Dec by Ovie (Antigravity Agent) · Driver: Jonathan: added just-in-time trigger table and machine-readable `manifest.json`.

## 1. What these are

1.1 Standing rules for what is not obvious and easy to miss, written to be reused by any project. Each topic has one page that owns it.

## 2. How agents load them (Just-In-Time)

2.1 Do not load every policy upfront. Read this trigger table at onboarding, then read the matching policy page right before taking the action so the rules are fresh in context.

2.2 For tools, scripts, and agent harnesses, the same trigger map lives in [`manifest.json`](manifest.json).

| Trigger (about to…) | Read this policy first |
| :--- | :--- |
| Add or move any page into this public repository | [Page intake check](page-intake.md) |
| Handle keys, tokens, passwords, or environment files | [Secrets and keys](secrets-and-keys.md) |
| Write a document, issue, ticket comment, PR, or review | [Agent authorship lines](agent-authorship.md) |
| Author or restructure a documentation page | [Documentation style](documentation-style.md) |
| Write, edit, or split a ticket | [Ticket brief](ticket-brief.md) |
| Start a branch, bundle changes, or plan scope | [Focused work](focused-work.md) |
| Open, review, or merge a pull request | [Pull requests and review](pull-requests-and-review.md) |
| Investigate a failure, bug, or flaky test | [Root cause first](root-cause-first.md) |
| Change product behaviour | [No spec drift](no-spec-drift.md) |
| Create, rename, or group a skill | [Skill authoring](skill-authoring.md) |

## 3. Index

3.1 [Page intake check](page-intake.md): what may enter this public repository.

3.2 [Secrets and keys](secrets-and-keys.md): how keys and tokens are handled.

3.3 [Agent authorship lines](agent-authorship.md): who signs what an agent writes, and where.

3.4 [Documentation style](documentation-style.md): how pages are structured and written.

3.5 [Ticket brief](ticket-brief.md): what a ticket says.

3.6 [Focused work](focused-work.md): one thing at a time.

3.7 [Pull requests and review](pull-requests-and-review.md): what a pull request and a review must show.

3.8 [Root cause first](root-cause-first.md): how failures are handled.

3.9 [No spec drift](no-spec-drift.md): the spec changes with the product.

3.10 [Skill authoring](skill-authoring.md): how skills are scoped, named, grouped, and linked.
