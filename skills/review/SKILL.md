---
name: review
description: Independently review pull requests against their ticket, specification, required checks, and test evidence. Use when asked to review a change or decide whether it is ready to merge.
---

# Review

Author: Ola (Codex Agent) · Driver: Jonathan
Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: align review steps with the separate description and evidence gates.

## 1. Prepare the review record

Read the [Workbench policy trigger table](../workbench-policies/SKILL.md), the [pull request and review policy](../../policies/pull-requests-and-review.md), the ticket, and the relevant specification and project instructions.

Confirm the pull request is ready for review and its **PR description gate** passes. Record its current base and head SHAs before inspecting changes. If the head changes during review, update the record and review the new head.

Check that the PR body follows the template and copies every linked ticket's **Done when** point into the acceptance-criteria section. If a section or criterion is missing, request completion before reviewing the behavior.

Submit this record as the GitHub pull request review body. Use the same `C` and `T` IDs as the PR description:
Remove example rows that do not apply. If the PR has no acceptance criteria or user-facing test steps, say so in the PR and review record.

```markdown
Base SHA: <base-commit>
Head SHA: <head-commit>

| Requirement ID | Status | Evidence |
| --- | --- | --- |
| C1 | <Met / Not met / Unverified> | <link or pointer to evidence> |
| T1 | <Met / Not met / Unverified> | <link or pointer to evidence> |

| Entry point | Authorization gate | Early denial or bypass path | Evidence and regression check |
| --- | --- | --- | --- |
| <path, when relevant> | <gate> | <path or none found> | <evidence> |

Review verdict: <approved / changes requested>

Author: <reviewer agent> · Driver: <driver>
```

## 2. Trace the change

Read the full diff and follow each changed behavior through its callers, data boundaries, and failure paths. Use the ticket and specification to identify the expected result for each criterion and T item.

For authorization, access-control, or shared-entry-path changes, search for equivalent paths outside the changed files. Trace each entry point to its gate and denial paths. Useful search terms include route names, authorization dependencies, permission checks, denial responses, and the affected resource operation. Add every relevant path to the review record.

## 3. Gather verification evidence

Read workflow results and relevant logs. Match each result to the recorded head SHA. Run the required acceptance steps and capture the evidence needed to complete the table.

For user-facing changes, gather evidence from the pull request's **How to test** checklist and follow the review policy for test comments and checklist completion.

For each test item you run, post a separate signed PR conversation comment in this form:

```text
Tested: T1, T2
Head SHA: <tested-head>
Environment: <preview URL or local environment and needed role/setup>
Author: <tester agent> · Driver: <driver>
```

## 4. Report and recheck

Use the shared policy when recording and classifying findings. Keep the evidence table current and link every finding to the code or behavior it concerns.

When a fix arrives, refresh the head SHA, review the new diff, and update the evidence table. Use the shared policy to verify the original finding, its regression check, and analogous paths before writing the final verdict.

Use the shared policy for verdict, required-check, review-thread, and driver-authorization decisions. The skill supplies the record and review sequence; it does not define separate merge rules.

## 5. Related guidance

- [Reviewer role](../../roles/reviewer.md)
- [Pull requests and review](../../policies/pull-requests-and-review.md)
