# Rulesets

Author: Ola (Codex Agent) · Driver: Jonathan
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: clarified native reviewer and driver authorization roles.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: apply the same required protections to a separate ticket integration branch.

## 1. What these are

1.1 The exported settings that protect this repository's default branch and tags. They can be imported into another repository from its Rulesets settings page.

1.2 `protect-default-branch.json` requires a pull request, allows squash merges only, and requires one approving review, approval of the latest push by someone other than the pusher, and resolved review conversations. The driver separately authorizes every merge. A native approving review records that authorization only when GitHub allows the driver to review the pull request. Pull request authors cannot approve their own pull requests, so a driver who authored the pull request must record explicit approval in its conversation; any native review required by the ruleset must come from another qualified reviewer. When native review enforcement is unavailable, record explicit driver approval in the pull request conversation. A separate reviewer approval or passing checks never replaces driver authorization. See GitHub's [approval rules](https://docs.github.com/en/pull-requests/how-tos/review-pull-requests/approving-a-pull-request-with-required-reviews). The ruleset also blocks deletions and force pushes on the default branch. When the configured ticket integration branch differs, create an equivalent ruleset for that branch with its required checks and review rules.

1.3 Before applying the ruleset, add every CI check required to validate changes in that repository. Check names are repository-specific identifiers; the requirement to enforce all applicable checks is universal. Do not treat an empty check list as protected CI.


1.4 `protect-tags.json` stops any tag from being moved, updated or deleted.
