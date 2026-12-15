# Pull requests and review

Author: Okon (Claude Agent) · Driver: Jonathan
Updated 2 Dec by Ovie (Antigravity Agent) · Driver: Jonathan: added rule 3.2 requiring all review threads to be resolved before merge.
Updated 3 Dec by Ovie (Antigravity Agent) · Driver: Jonathan: added rule 1.5 requiring a How to test checklist on user-facing pull requests.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require completed pull requests to move to ready and notify the reviewer.
Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: clarify explicit user merge approval and required-check gates.
Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: make the driver the explicit merge authorizer.
Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require an evidence table, authorization-path inventory, and regression retest.
Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: define separate PR description and review evidence checks, and clarify readiness.

## 1. Pull requests

### 1.1 Branch and commit

Do not push to or work directly on the base or live branch. Every change reaches it through a pull request, opened as a draft after the first commit.

Stage specific files, never everything at once. Keep credentials, local environment files, local databases, and generated files out of every commit (see [secrets and keys](secrets-and-keys.md)).

### 1.2 Pull request description

The description names the ticket, says the problem and result, names the spec that changed, and carries the author and driver lines. Complete every section of the template or mark it none.

The author lists checks that ran and checks that did not run. A skipped check counts as not run.

For an interface or user-facing change, the description includes a **How to test** checklist with item IDs (`T1`, `T2`, `T3`…), preview link, and setup or role needed so a tester can verify it without guessing.

Copy each ticket's **Done when** point into **Acceptance criteria** exactly, including its ticket number, and give it an ID (`C1`, `C2`, `C3`…). List each user-facing test step as a checkbox with a stable `T` ID, environment, and required setup or role. For a section that does not apply, state why.

### 1.3 Ready for review

Keep the pull request in draft until implementation is complete, author-run checks pass on the current head, and the **PR description gate** passes. That gate checks that the template is complete, every linked ticket's **Done when** point is copied into **Acceptance criteria** with a `C` ID, each user-facing test step has a `T` ID plus environment and setup or role, and every inapplicable section has a reason. The reviewer record and acceptance tests are completed after the PR is marked ready, so they are not prerequisites for readiness. Then mark the pull request ready for review and notify the assigned reviewer. If a failed author check can be fixed, keep working instead of requesting review. Report a genuine blocker promptly.

## 2. Review

### 2.1 Review record

Record the exact base and head commit SHAs reviewed. Build a table with one row for every linked ticket's **Done when** criterion and every **How to test** item. Each row has its ID or criterion, a status of **Met**, **Not met**, or **Unverified**, and a link or pointer to the evidence.

Check that the PR description follows the template and reproduces every linked ticket's **Done when** point. Missing sections or omitted, changed, or untraceable criteria are blocking findings.

Mark a criterion **Met** only when evidence demonstrates it. A required criterion marked **Not met** or **Unverified** is blocking.

### 2.2 Automation and checks

Read what automation actually did, not only its colour. A step marked skipped means that check did not happen. Inspect relevant logs and confirm results belong to the exact head SHA in the review record.

The **PR description gate** validates the PR template and confirms that every linked ticket's **Done when** point is represented. It can pass before review. The **Review evidence gate** validates that the review record matches the current base and head, every declared `C` and `T` item has a met evidence row, every user-facing test item has a standalone signed record for the current head, and review threads are resolved. It checks record structure and links; it does not judge whether evidence proves the behavior. The reviewer remains responsible for that judgment.

### 2.3 Acceptance testing

For an interface or user-facing change, the reviewer owns seeing that testing happens and runs **How to test** by default without waiting for a separate tester. Other testers may also verify all or part of the checklist.

Each tester posts a **standalone** signed test comment, separate from review or verdict text, listing the exact item IDs verified (for example, `Tested: T1, T2`), the tested head SHA, and the environment. Every item (`T1`…`Tn`) must be covered by at least one signed test comment for the current head and ticked (`[x]`) in **How to test** before merging.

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

Before merging, all required CI checks must have completed successfully on the current pull request head, including the **PR description gate** and **Review evidence gate**. A missing, skipped, pending, or failing required check blocks the merge. Workbench's exported default-branch ruleset requires both gates and resolved review conversations; repositories adopting Workbench must apply equivalent protections before claiming compliance. If a repository has no required checks configured, the reviewer records that and the owner may proceed only with explicit driver authorization.

### 3.3 Merge method

Use squash merge so one commit remains per change.
