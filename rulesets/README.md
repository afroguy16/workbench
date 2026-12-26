# Rulesets

Author: Ola (Codex Agent) · Driver: Jonathan

Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require the description and review evidence gates plus conversation resolution.

Updated 15 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: enable stale approval dismissal and explain how to verify it.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: clarified native reviewer and driver authorization roles.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: apply the same required protections to a separate ticket integration branch.

## 1. What these are

1.1 The exported settings that protect this repository's default branch and tags. They can be imported into another repository from its Rulesets settings page.

Import `protect-default-branch.json` in Settings → Rules → Rulesets, apply it to the default branch and confirm it is active. Import `protect-tags.json` separately if tag protection is needed.

The default-branch ruleset enables **Dismiss stale pull request approvals when new commits are pushed**. When the reviewed diff changes, GitHub dismisses the old approval. Review the new changes before approving again. This setting does not by itself require an approval to merge.

Verify the live rule and current-head review checks after applying it. Where the GitHub plan does not support rulesets or branch protection for a private repository, record that limitation and use the review status check for current-head evidence. A check only prevents merging when branch protection or a ruleset requires it.

1.2 `protect-default-branch.json` requires a pull request, allows squash merges only, requires one independent approval and approval of the latest push by someone other than the pusher, resolved review conversations, and passing **PR description gate**, **Review evidence gate**, and **Review status gate** checks for every change to the default branch. The description gate checks the required PR body and ticket criteria before review. The evidence gate checks the reviewer record, test evidence, and resolved conversations before merge. The driver separately authorizes every merge. A native approving review records that authorization only when GitHub allows the driver to review the pull request. Pull request authors cannot approve their own pull requests, so a driver who authored the pull request must record explicit approval in its conversation; any native review required by the ruleset must come from another qualified reviewer. When native review enforcement is unavailable, record explicit driver approval in the pull request conversation. A separate reviewer approval or passing checks never replaces driver authorization. See GitHub's [approval rules](https://docs.github.com/en/pull-requests/how-tos/review-pull-requests/approving-a-pull-request-with-required-reviews). The ruleset also blocks deletions and force pushes. When a configured ticket integration branch differs from the default branch, create an equivalent ruleset for that branch with its required checks and review rules.

1.3 Before applying the ruleset, add every CI check required to validate changes in that repository. Check names are repository-specific identifiers; the requirement to enforce all applicable checks is universal. Do not treat an empty check list as protected CI.

1.4 `protect-tags.json` stops any tag from being moved, updated or deleted.

1.5 The reusable [review status workflow](../.github/workflows/review-status-gate.yml) reports an active changes-requested review as a failing check. Repositories must add **Review status gate** to their required checks for the red result to block merging. See [reviewer app setup](../docs/reviewer-app.md).
