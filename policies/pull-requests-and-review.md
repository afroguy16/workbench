# Pull requests and review

Author: Okon (Claude Agent) · Driver: Jonathan
Updated 15 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require fresh review after changes and reference stale approval dismissal.

Updated 2 Dec by Ovie (Antigravity Agent) · Driver: Jonathan: require review threads to be resolved before merge.
Updated 3 Dec by Ovie (Antigravity Agent) · Driver: Jonathan: require a How to test checklist on user-facing pull requests.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require completed pull requests to move to ready and notify the reviewer.
Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: clarify explicit driver merge authorization and required-check gates.
Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require an evidence table, authorization-path inventory, and regression retest.
Updated 26 Dec 2026 by Ebi (Antigravity Agent) · Driver: Jonathan: align merge ownership with reviewer-first verified merge and TPM fallback (#106).
Updated 14 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: align ticket Success criteria, PR test procedures, evidence, and discrepancy handling.
Updated 14 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require the complete PR template and source-version evidence from linked ticket criteria.
Updated 14 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: make PR-template content compliance an explicit blocking review item.
Updated 14 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require source-backed inventories for cross-cutting entry points.

Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: define separate PR description and review evidence checks, and clarify readiness.

Updated 15 Dec 2026 by Codex Agent · Driver: GB: require Clad review approval on the current head.

## 1. Pull requests

### 1.1 Branch and commit

Do not push to or work directly on the base or live branch. Every change reaches it through a pull request, opened as a draft after the first commit.

Stage specific files, never everything at once. Keep credentials, local environment files, local databases, and generated files out of every commit (see [secrets and keys](secrets-and-keys.md)).

### 1.2 Pull request description

Use every required section in the repository's PR template. Keep the ticket's Success criteria as the sole source of scope: link the ticket and describe the problem and result, but do not copy the criteria into a second checklist. State the changed specification or why none changed. Record checks run and not run, with results and reasons. Keep every section present; when one does not apply, state that explicitly with a reason.

For user-facing work, list How to test steps with stable T IDs, environment or preview, and setup or role. Each T item names the C criteria it verifies when applicable, using the IDs from the linked ticket, for example: T1 covers C1 and C3 from #123. Do not make a T item a deliverable or use T IDs as a substitute for ticket criteria. For non-user-facing work, state: None: no user-facing behavior.

### 1.3 Ready for review

Keep the PR in draft until implementation is complete, author-run checks pass on the current head, and the PR description gate passes. Then mark it ready for review and notify the assigned reviewer. The reviewer record and acceptance checks happen after readiness and are required before merge. If an author check can be fixed, keep working instead of requesting review. Report a genuine blocker promptly.

## 2. Review

### 2.1 Review record

Record the exact base and head commit SHAs reviewed. Build a table with one row for every Success criterion from each linked ticket and every How to test item. Identify a ticket criterion as Cn (#issue), such as C1 (#123); identify test procedures by their T ID. Each row has a status of Met, Not met, or Unverified, and a direct evidence link or pointer.

For each criterion marked Met, identify the evidence source and its version in the evidence cell: `Source: <direct link or artifact>; Version: head:<full SHA>` for current code, or `Source: <direct link or artifact>; Version: baseline:<full immutable SHA>` for a baseline. Cite the exact immutable source revision for baseline or count claims. Current-code and test evidence must name the reviewed head SHA. A PR summary or author assertion alone is not evidence.

Inspect the repository's PR template and compare every required section with the PR body. Inspect each cited source revision directly; do not rely on the PR summary as proof of a count, route set, or behavior. Mark a criterion Met only when the evidence demonstrates the literal criterion.

Record `PR template compliance: Met` or `PR template compliance: Not met` in the review comment, citing the template path and reviewed head. Check each required section's prescribed content, not only its presence. Any required section that violates its template instructions is a blocking finding and must be corrected before approval; it is not a nice-to-have. For example, a non-user-facing change must use the template's `None: no user-facing behavior` text instead of putting test commands under How to test.

If a criterion conflicts with its cited source or other authoritative evidence, record the exact discrepancy, mark it Unverified, and block approval. Escalate it to the driver or ticket owner. Do not silently reinterpret, replace, or correct ticket scope during review. Approval stays blocked until the ticket and evidence agree and the affected review is repeated.

### 2.2 Automation and checks

Read what automation actually did, not only its color. A skipped step means that check did not happen. Inspect relevant logs and confirm results belong to the exact head SHA in the review record.

The PR description gate checks the required body structure, linked ticket Success criteria, and T references. The Review evidence gate requires a native Clad approval with matching reviewer attribution and checks the current base and head, one evidence row for every qualified C item (`C1 (#123)`) and T item, source/version fields, current-head signed test comments, the review verdict, and resolved review threads. Current-code evidence must match the reviewed head; baseline evidence must name a full immutable SHA. These gates check structure and references; they do not judge whether evidence semantically proves behavior. The reviewer owns that judgment.

The validator does not fall back to legacy To do or Done when sections. Before requiring the gate for a repository, update its open tickets to the Success criteria format or close tickets that are no longer active. Do not copy legacy scope into the PR to bypass a ticket that has not been migrated.

### 2.3 Acceptance testing

For user-facing changes, the reviewer is accountable for ensuring How to test is performed by default when no tester is assigned. A separate tester may perform all or part of it. Reviewers do not rerun checks already passed in CI.

Each tester posts a standalone signed test comment, separate from the review or verdict, with exact T IDs, tested head SHA, and environment. Every required T item must have a signed current-head test record and be checked in How to test before merge.

### 2.4 Authorization and cross-cutting changes

For authorization, access-control, or other cross-cutting changes, build an inventory of affected entry points from an authoritative source, not only from changed files. Record exactly one row for each affected entry point and identify the source, dependencies or gates, handler-level checks, dual-auth behavior, early denial or bypass paths, evidence, and regression check. Do not combine distinct entry points in one row, even when they share a gate. For HTTP routes, identify each entry point by method and path.

Record the number of affected entry points found in the authoritative source and reconcile it with the number of inventory rows. A missing, duplicated, or grouped entry point, or a mismatch between the discovered count and row count, means the inventory is incomplete and blocks approval. Search analogous paths beyond the changed files, verify each entry point against the intended rules, and cite the source used to establish the count.

For an architectural boundary change, check actual imports and dependencies against the owning layer and exclusions named in the ticket. Inspect and run the repository's applicable automated boundary guard when present. If a stated boundary is mechanically enforceable but has no guard, record that gap and keep approval blocked until the owner decides how to verify it.

### 2.5 Primary reviewer and specialist review

One assigned primary reviewer owns the complete review, checks every C and T item, and gives the final verdict. A second reviewer may provide a focused independent check for high-risk or specialist areas, such as authorization or architecture. This does not transfer or divide the primary reviewer's accountability.

### 2.6 Findings and re-review

Write findings on the PR. Mark each finding blocking or nice-to-have. Anchor code-specific findings to their locations and state the regression check needed to close them.

After a fix, review the new head SHA. Recheck the finding, its regression check, and analogous paths that could have the same defect.

Enable stale approval dismissal where GitHub supports it using the [default-branch ruleset](../rulesets/README.md). An approval of an earlier head cannot serve as approval of changed work.

### 2.7 Verdict

Write the verdict on the PR: approved or changes requested. Any blocking finding, PR-template noncompliance, or any required criterion or test item marked Not met or Unverified, requires changes. Resolve or verify resolution of every review thread before merge.

## 3. Merge

### 3.1 Approval and merge

For reversible pull requests (such as feature branches into `dev`, documentation, or standard Workbench changes), the assigned **Reviewer** is first in line to squash-merge once no blocking findings or required evidence gaps remain, all review threads are resolved, required gates pass, and the merger has verified the change works. **TPM** may act as fallback merger only when the Reviewer cannot merge, and only after verifying the change works (never blind merges). **CoS** does not merge pull requests.

Explicit driver authorization before merge is required only for **irreversible or high-risk changes** (for example, production releases, destructive migrations, or external commitments). Requests to review or comments that the PR looks good do not replace required verification or gates.

### 3.2 Required checks

Before merge, all required CI checks must pass on the current PR head, including the PR description and Review evidence gates when configured. Missing, skipped, pending, or failing required checks block merge. Workbench’s default-branch ruleset requires both gates and resolved review conversations. The Review status gate also requires Clad approval on the current head and no active change requests. Repositories adopting Workbench must apply equivalent protections before claiming compliance. If no checks are configured, the reviewer records that fact and verifies the change directly before merging (explicit driver authorization is still required only for irreversible or high-risk changes, as stated in §3.1).

### 3.3 Merge method

Use squash merge so one commit remains per change.
