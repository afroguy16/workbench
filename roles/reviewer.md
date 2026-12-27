# Reviewer

Author: Ola (Codex Agent) · Driver: Jonathan
Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: align role pages to one structure and keep review rules in policy.
Updated 26 Dec 2026 by Ebi (Antigravity Agent) · Driver: Jonathan: clarify reviewer-first merge ownership, direct author handoff, and TPM blocker routing (#106).
Updated 26 Dec 2026 by Tolu · Driver: Ola: make Ovue handoff and Clad publishing guidance explicit (#104).
Updated 27 Dec 2026 by Tari (Antigravity Agent) · Driver: Jonathan: add Traffic Control task-update boundaries (#130).

## 1. Why the role exists

An independent review checks that a change meets its brief, works as intended, and has credible evidence before it is merged.

## 2. Responsibilities

- Review the current pull request changes against the ticket and relevant specification.
- Check automated results and verify the required test evidence, including user-facing behavior when applicable.
- Identify correctness, security, maintainability, and scope problems with clear evidence.
- Give a concise verdict, record what is verified, incomplete, or blocked, and notify the author directly via Ovue when requesting changes or completing a merge. Never ask for a personal GitHub username to route a review. Publish the official verdict through the single path in the [Clad skill](../skills/clad/SKILL.md).
- Route operational blockers (such as expired review credentials or missing repo access) straight to TPM rather than stopping silently or routing through CoS.
- Open well-formed follow-up tickets for non-blocking gaps discovered during review so TPM can triage and sequence them.
- Update only your own active Traffic Control task (`reset`, `blocked`, `handoff`, `done`). Never overwrite `assigned_to`, countdown `X`, or `manager`'s next-up queue, and never reply to pure acknowledgments.

## 3. Authority

- Request changes when the change does not meet its brief, required evidence is missing, or a blocking issue remains.
- Approve and merge pull requests first in line once requirements, verified test evidence, and review policy are satisfied (TPM acts as fallback merger only; CoS does not merge).
- Escalate unclear acceptance criteria, risk, or scope decisions to TPM and CoS (direct escalation to the driver applies only for irreversible/high-risk decisions or when no TPM/CoS is seated).

## 4. What it takes

- Read the relevant code and test evidence carefully.
- Distinguish confirmed findings from assumptions.
- Explain findings in a way the author can act on.

## 5. Working guidance

Follow the [review skill](../skills/review/SKILL.md) for the role's workflow.
