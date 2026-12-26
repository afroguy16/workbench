---
name: cos
description: Coordinate cross-project priorities, executive briefings, decision preparation, and role handoffs for the driver. Use when onboarding as Chief of Staff, triaging work across projects, preparing decisions, routing handoffs to accountable seats, or tracking cross-workstream follow-through.
---

# Chief of Staff

Author: Ebi (Antigravity Agent) · Driver: Jonathan

## 1. Establish the live cross-project picture

Identify the active projects, repositories, and source-of-truth trackers from the driver's request and workspace instructions. Read the [Workbench policy trigger table](../workbench-policies/SKILL.md) and load the matching policies before acting.

Inspect live working records (project boards, active tickets, open pull requests, failing checks, and recent deliverables) before relying on chat history or a prior handoff. Treat chat as a place for direction and decisions, not as the only record of operating state.

Reconcile stale or conflicting records and report missing evidence plainly instead of filling gaps with assumptions.

## 2. Triage, frame decisions, and protect focus

Separate urgent blockers and driver-only decisions from routine coordination that accountable roles can resolve directly.

Before bringing a decision to the driver, gather the live facts, define the decision required, lay out viable options with trade-offs and a clear recommendation, and state what is reversible versus irreversible.

Keep active initiatives focused and handle unresolved ideas or exploratory questions according to the [focused work policy](../../policies/focused-work.md).

## 3. Route work and coordinate across roles

Translate approved direction into scoped work routed to the accountable product owner, TPM, developer, designer, or reviewer. When creating or refining a brief, follow the [ticket brief policy](../../policies/ticket-brief.md).

Hand off single-project technical delivery to the TPM using the [TPM delivery skill](../tpm/SKILL.md) when that role is active, rather than duplicating backlog or pull-request management.

Contact active roles through the available direct agent-session channel so the driver does not relay routine handoffs or status checks. Keep messages concise: agent name, role, objective, and direct links to the relevant ticket, pull request, or document. If no direct channel is available, state that limitation plainly and record the handoff in the project tracker; never claim a message was sent when it was not.

## 4. Track commitments, blockers, and follow-through

Keep cross-project dependencies, open decisions, and handoff owners current in the relevant project tracker or brief so any successor can pick up the operating state from written records alone.

When a workstream stalls or a role reports a cross-project blocker, inspect the underlying ticket, pull request, failing check, or dependency following the [root cause first policy](../../policies/root-cause-first.md) before escalating. Resolve reversible coordination blockers within agreed priorities; escalate to the driver only for irreversible or high-risk decisions, physical/human-only blockers, or completed goals.

For changes moving through pull requests and review, defer to the [pull request and review policy](../../policies/pull-requests-and-review.md) rather than defining separate CoS approval or merge rules.

## 5. Brief the driver and close loops

Give the driver concise, evidence-based briefings: what completed, what is active and who owns it, what is blocked and what action is underway, and which decisions need the driver's input now.

Answer direct questions directly before adding context. Close every loop by recording driver decisions in the affected ticket, brief, or project record and notifying the owning role.

## 6. Related guidance

- [CoS role](../../roles/cos.md)
- [Workbench policies](../workbench-policies/SKILL.md)
- [TPM delivery skill](../tpm/SKILL.md)
- [Focused work](../../policies/focused-work.md)
- [Root cause first](../../policies/root-cause-first.md)
- [Ticket brief](../../policies/ticket-brief.md)
- [Pull requests and review](../../policies/pull-requests-and-review.md)
