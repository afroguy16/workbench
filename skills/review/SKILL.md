---
name: review
description: Independently review pull requests against linked ticket Success criteria, the repository PR template, source evidence, required checks, and test procedures. Use when asked to review a change or decide whether it is ready to merge.
---

# Review

Author: Ola (Codex Agent) · Driver: Jonathan
Updated 14 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require direct source checks, discrepancy escalation, full PR structure checks, and route-level inventories.
Updated 14 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require qualified C evidence, source/version fields, and examples for reviewer judgment.
Updated 14 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: make PR-template content compliance an explicit blocking review item.
Updated 14 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: generalize source-backed inventories for cross-cutting entry points.
Updated 14 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: link generic review cases with attributed first-person lessons.

## 1. Prepare the review

Read the [Workbench policy trigger table](../workbench-policies/SKILL.md), the [pull request and review policy](../../policies/pull-requests-and-review.md), the complete linked ticket, the repository PR template, the relevant specification, and project instructions.

Confirm the pull request is ready for review. Record its current base and head SHAs before inspecting changes. If the head changes during review, update the record and review the new head.

Use the linked ticket's Success criteria as the complete scope. Do not copy, infer, or silently rewrite criteria from the PR summary. For each criterion, inspect any cited immutable source at the exact revision. If the criterion and source disagree, mark it Unverified, record the exact discrepancy, and block approval until the driver or ticket owner corrects the ticket and the affected review is repeated.

Compare every required section in the repository's PR template with the PR body. Check each section's prescribed content, not only its presence. Record `PR template compliance: Met` or `PR template compliance: Not met` in the review comment, citing the template path and reviewed head. A required section that violates its template instructions is a blocking finding, not a nice-to-have. For example, a non-user-facing change that lists test commands under How to test instead of the required `None: no user-facing behavior` is noncompliant and blocks approval.

## 2. Trace scope and architecture

Read the full diff and trace each change through callers, data boundaries, and failure paths. Map each linked ticket criterion to direct evidence. A PR summary or author assertion is not evidence by itself.

For architecture-boundary changes, inspect imports and dependencies against the owning layer and exclusions named in the ticket. Inspect and run the repository's applicable automated boundary guard when present. Record the paths, result, and exact head SHA.

For authorization, access-control, or other cross-cutting changes, derive an inventory of affected entry points from an authoritative source, not only from changed files. Record exactly one row for each affected entry point. Do not group distinct entry points even when they share a gate. For HTTP routes, identify each entry point by method and path. Each row records its source, dependencies and gates, handler-level checks, dual-auth behavior, early denial or bypass paths, evidence, and regression check. Record the affected-entry-point count from the authoritative source and reconcile it with the table row count. A missing, duplicated, or grouped entry point, or a count mismatch, means the inventory is incomplete and blocks approval. Search analogous paths beyond the changed files and cite the source used to establish the count.

## 3. Gather verification evidence

Read workflow results and relevant logs. Match each result to the recorded head SHA. Do not rerun automated checks that already passed in CI. Reviewers perform required acceptance checks that are not automated when no tester is assigned.

For user-facing changes, follow the PR's How to test procedures. The assigned primary reviewer remains accountable for ensuring all required procedures are covered, even when a specialist or another tester performs a check.

Use this record when publishing the review through [Clad](../clad/SKILL.md):

Author: <reviewer agent> · Driver: <driver>

Base SHA: <base-commit>
Head SHA: <head-commit>
PR template compliance: <Met / Not met> — <template path, required sections/content checked>

| Requirement ID | Status | Evidence |
| --- | --- | --- |
| C1 (#123) | <Met / Not met / Unverified> | Source: <direct link or artifact>; Version: head:<full SHA> or baseline:<full immutable SHA> |
| T1 | <Met / Not met / Unverified> | Source: <direct test/CI evidence>; Version: head:<full reviewed SHA> |

Affected entry points found: <count>; source: <authoritative source>
Inventory rows: <count>; this must match the affected-entry-point count

| Entry point (HTTP method + path for HTTP routes) | Gate and handler checks | Early denial or bypass path | Evidence and regression check |
| --- | --- | --- | --- |
| <one entry point only> | <gate and checks> | <denial path or none found> | <evidence and check> |

Review verdict: <approved / changes requested>

Each C row identifies its ticket, for example C1 (#123). Evidence names its source and version in the required format. Evidence for baseline or count criteria cites the exact immutable source revision. Current-code and CI evidence identifies the reviewed head or a CI record tied to it. Do not mark a criterion Met unless its evidence demonstrates the literal criterion.

If a criterion conflicts with its source, record both values or behaviors, mark it Unverified, and request a ticket correction. Do not approve while that conflict is open.

## 4. Review examples

Read relevant cases in the [review casebook](cases.json) when the changed area matches a recorded failure. The casebook separates verified evidence from the reviewer's first-person explanation and links each correction to the policy. Record UTC incident and recording timestamps and direct public evidence URLs for each case. Mark unavailable incident times or public links explicitly.

- **Ticket conflicts with cited source:** record the criterion and source values, set the criterion to Unverified, and block approval until the ticket is corrected and the affected review is repeated.
- **Architecture boundary:** compare actual imports and dependencies with the ticket's named owner layer and exclusions; record the paths and boundary-guard result.
- **Cross-cutting entry points:** list every affected entry point in its own row and reconcile the row count with the authoritative source. For HTTP routes, use one method-and-path per row. A grouped label such as “admin routes,” or an unexplained count mismatch, is incomplete and blocks approval.

## 5. Report and re-review

Publish findings and the verdict through Clad using the matching native review event. Arrange a trusted operator if the runtime cannot supply Clad credentials. Mark each finding blocking or nice-to-have. Anchor code-specific findings to their locations and state the regression check needed to close them.

After a fix, refresh the head SHA, inspect the new diff, and recheck the finding, its regression check, and analogous paths. Keep one primary reviewer accountable for the complete review. A second reviewer may provide a focused independent check for high-risk or specialist areas, but does not replace the primary review.

Use the shared policy for verdict, required-check, review-thread, and driver-authorization decisions. The skill provides the review workflow and record; it does not define separate merge rules.

## 6. Related guidance

- [Reviewer role](../../roles/reviewer.md)
- [Pull requests and review](../../policies/pull-requests-and-review.md)
