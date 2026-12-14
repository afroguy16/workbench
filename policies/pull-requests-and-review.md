# Pull requests and review

Author: Okon (Claude Agent) · Driver: Jonathan
Updated 2 Dec by Ovie (Antigravity Agent) · Driver: Jonathan: added rule 3.2 requiring all review threads to be resolved before merge.
Updated 3 Dec by Ovie (Antigravity Agent) · Driver: Jonathan: added rule 1.5 requiring a How to test checklist on user-facing pull requests.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require completed pull requests to move to ready and notify the reviewer.
Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: clarify explicit user merge approval and required-check gates.
Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: make the driver the explicit merge authorizer.
Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require an evidence table, authorization-path inventory, and regression retest.
Updated 14 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: define a required status check for active changes-requested reviews.

## 1. Pull requests

### 1.1 Branch and commit

Do not push to or work directly on the base or live branch. Every change reaches it through a pull request, opened as a draft after the first commit.

Stage specific files, never everything at once. Keep credentials, local environment files, local databases, and generated files out of every commit (see [secrets and keys](secrets-and-keys.md)).

### 1.2 Pull request description

The description names the ticket, says the problem and result, names the spec that changed, and carries the author and driver lines. Complete every section of the template or mark it none.

The author lists checks that ran and checks that did not run. A skipped check counts as not run.

For an interface or user-facing change, the description includes a **How to test** checklist with item IDs (`T1`, `T2`, `T3`…), preview link, and setup or role needed so a tester can verify it without guessing.

### 1.3 Ready for review

When implementation and its required checks are complete, the author marks the pull request ready for review and notifies the assigned reviewer. If a failed check can be fixed by the author, the author keeps working instead of requesting review. Report a genuine blocker promptly.

## 2. Review

### 2.1 Review record

Record the exact base and head commit SHAs reviewed. Build a table with one row for every linked ticket's **Done when** criterion and every **How to test** item. Each row has its ID or criterion, a status of **Met**, **Not met**, or **Unverified**, and a link or pointer to the evidence.

Mark a criterion **Met** only when evidence demonstrates it. A required criterion marked **Not met** or **Unverified** is blocking.

### 2.2 Automation and checks

Read what automation actually did, not only its colour. A step marked skipped means that check did not happen. Inspect relevant logs and confirm results belong to the exact head SHA in the review record.

### 2.3 Acceptance testing

For an interface or user-facing change, the reviewer owns seeing that testing happens and runs **How to test** by default without waiting for a separate tester. Other testers may also verify all or part of the checklist.

Each tester posts a **standalone** signed test comment, separate from review or verdict text, listing the exact item IDs verified (for example, `Tested: T1, T2`). Every item (`T1`…`Tn`) must be covered by at least one signed test comment and ticked (`[x]`) in **How to test** before merging.

### 2.4 Authorization and cross-cutting changes

For changes to authorization, access control, or shared entry paths, inventory every affected entry point, authorization gate, and early denial path. Search analogous paths beyond the changed files, verify each path against the intended access rules, and record its evidence and regression check.

### 2.5 Findings and re-review

Write findings on the pull request. Mark each finding blocking or nice-to-have. Anchor a code-specific finding to its line and state the regression check needed to close it.

After a fix, review the new head SHA. Recheck the finding, its regression check, and analogous paths that could have the same defect.

### 2.6 Verdict

Write the verdict on the pull request: **approved** or **changes requested**. Any blocking finding, or any required acceptance criterion that is **Not met** or **Unverified**, requires changes. Resolve or verify resolution of every review thread before merge.

## 3. Merge

### 3.1 Approval and merge

The owner may merge after the driver explicitly authorizes the merge in the active task conversation (for example, by saying “merge it”), no blocking findings or required acceptance gaps are open, and all review threads are resolved. A separate GitHub “Approve” review is not required unless repository branch protection requires it. Requests to review, comments that the PR looks good, or approval of the work without explicit merge authorization do not authorize a merge.

### 3.2 Required checks

Before merging, all required CI checks must have completed successfully on the current pull request head. A missing, skipped, pending, or failing required check blocks the merge. Repositories adopting the reviewer workflow require the **Review status gate**, which fails while an active changes-requested review remains. If the repository has no required checks configured, the reviewer records that and the owner may proceed only with explicit driver authorization.

### 3.3 Merge method

Use squash merge so one commit remains per change.
