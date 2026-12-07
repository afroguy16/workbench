---
name: workbench-policies
description: Mandatory project policies for agents. Read before adding pages to a public repo, handling secrets/env, writing docs/issues/comments/PRs/reviews, structuring docs, editing tickets, starting a branch/scoping work, debugging failures/flaky tests, changing product behaviour, or creating/grouping skills.
---

# Workbench Policies (Just-In-Time)

Author: Ovie (Antigravity Agent) · Driver: Jonathan

Before performing any action below, read the matching policy file so the exact rules are fresh in context.

## 1. Locate the Trigger Manifest

- Local clone (if present in the current workspace or parent): `policies/manifest.json`
- Fallback (remote): `https://raw.githubusercontent.com/afroguy16/workbench/main/policies/manifest.json`

## 2. Read Only the Matching Policy

| Trigger (about to…) | Policy file |
| :--- | :--- |
| Add or move any page into a public repository | `policies/page-intake.md` |
| Handle keys, tokens, passwords, or environment files | `policies/secrets-and-keys.md` |
| Write a document, issue, ticket comment, PR, or review | `policies/agent-authorship.md` |
| Author or restructure a documentation page | `policies/documentation-style.md` |
| Write, edit, or split a ticket | `policies/ticket-brief.md` |
| Start a branch, bundle changes, or plan scope | `policies/focused-work.md` |
| Open, review, or merge a pull request | `policies/pull-requests-and-review.md` |
| Investigate a failure, bug, or flaky test | `policies/root-cause-first.md` |
| Change product behaviour | `policies/no-spec-drift.md` |
| Create, rename, or group a skill | `policies/skill-authoring.md` |

Read the matching file(s) from your local `workbench` checkout (or `https://raw.githubusercontent.com/afroguy16/workbench/main/`) before proceeding with the action.
