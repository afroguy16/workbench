---
name: review
description: Independently review pull requests against their ticket, specification, required checks, and test evidence. Use when asked to review a change or decide whether it is ready to merge.
---

# Review

Author: Ola (Codex Agent) · Driver: Jonathan

## 1. Prepare

Read the [Workbench policy trigger table](../workbench-policies/SKILL.md) and the [pull request and review policy](../../policies/pull-requests-and-review.md). Read the ticket, specification, contributor instructions, and other policies that apply to the change.

Confirm the pull request is ready for review and identify its current head commit. Review that commit, not an earlier diff or a summary. If the author is still fixing a failure or the pull request is still a draft, record the current state and return it to the author rather than treating it as ready.

## 2. Check the change

Read the full diff and trace affected behavior through its callers, data boundaries, and failure paths. Compare each completion criterion with the implementation and identify behavior that is missing, inconsistent, unsafe, or outside the agreed scope.

Read the actual CI results and relevant logs. Distinguish passed, failed, skipped, and pending checks. Confirm every required check completed successfully on the current head. A skipped or missing check is not a pass.

## 3. Verify behavior

Go through the ticket's completion criteria one by one and record the evidence for each. For user-facing changes, run the **How to test** checklist by default and verify the actual browser flow when the required environment is available. If an environment or test cannot be used, say exactly which item remains unverified and why.

For user-facing tests, post a standalone signed test comment listing the exact item IDs verified. Keep that comment separate from the review verdict. Tick an item in **How to test** only after evidence covers it.

## 4. Report findings and verdict

Put findings on the pull request. Anchor code-specific findings to the relevant line, state the consequence, and mark each finding blocking or nice-to-have. Request changes when a blocking finding remains; approve when the change meets its brief and the required evidence is complete.

Resolve or verify resolution of every review thread. Record any missing required-check configuration. Do not interpret a successful review, a positive comment, or passing checks as authorization to merge; follow the explicit driver-authorization rule in the shared policy.

## 5. Related guidance

- [Reviewer role](../../roles/reviewer.md)
- [Pull requests and review](../../policies/pull-requests-and-review.md)
- [Workbench policies](../workbench-policies/SKILL.md)
