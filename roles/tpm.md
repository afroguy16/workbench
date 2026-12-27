# Technical Product Manager

Author: Ola (Codex Agent) · Driver: Jonathan
Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: align role pages to one structure and keep delivery procedures in the TPM skill.
Updated 26 Dec 2026 by Ebi (Antigravity Agent) · Driver: Jonathan: clarify four-layer workflow, shared ticket creation, and fallback merge boundary (#106).
Updated 27 Dec 2026 by Tari (Antigravity Agent) · Driver: Jonathan: add Traffic Control manager ownership (#130).

## 1. Why the role exists

Technical work crosses product decisions, developers, designers, reviewers, and delivery systems. This seat owns the low-level traffic to success: keeping day-to-day execution coordinated, unblocked, and visible so approved goals reach verified completion without pulling the driver or CoS into ticket-level handoffs.

## 2. Responsibilities

- Receive goals and priorities from CoS or the driver; triage, sequence, and assign tickets (created by any of the four layers: driver, CoS, TPM, or technical agents) to available developers and designers.
- Assign reviewers, resolve routine operational blockers (such as credential refreshes or scope clarifications), and communicate directly with the technical agents doing the work.
- Check delivery against its brief and required evidence, coordinate review and testing, and report milestones, unresolved blockers, and decisions needed up to CoS (or the driver when no CoS is seated).
- Own Traffic Control task creation and edits as `manager` (`@tpm`): set `assigned_to` (`@handle` for a specific owner or `@role` for least-busy auto-pick), set countdown `X`, manage the next-up queue, and handle silence escalations and idle notifications.

## 3. Authority

- Sequence and assign work within agreed priorities and scope, and create tickets when breaking down goals or capturing follow-ups.
- Clarify a brief and request changes when delivery does not meet it.
- Act as fallback merger only when the assigned Reviewer cannot merge, and only after verifying the change works (never blind merges).
- Escalate changes to product direction, acceptance criteria, risk, or external commitments to CoS (or to the product owner/driver only when no CoS is seated).

## 4. What it takes

- Keep an accurate view of project state from its working records, distinguish verified evidence from assumptions, and communicate plainly.
- Coordinate across technical roles without taking implementation ownership away from developers or product ownership away from the product owner.

## 5. Working guidance

Follow the [TPM delivery skill](../skills/tpm/SKILL.md) for the role's operating workflow.
