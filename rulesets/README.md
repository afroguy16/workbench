# Rulesets

Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require the description and review evidence gates plus conversation resolution.

Updated 15 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: enable stale approval dismissal and explain how to verify it.

## 1. What these are

1.1 The exported settings that protect this repository's default branch and tags. They can be imported into another repository from its Rulesets settings page.

1.2 `protect-default-branch.json` requires a pull request and passing **PR description gate** and **Review evidence gate** checks for every change to the default branch. The description gate checks the required PR body and ticket criteria before review. The evidence gate checks the reviewer record, test evidence, and resolved conversations before merge. The ruleset also blocks deletions and force pushes.

1.3 `protect-tags.json` stops any tag from being moved, updated or deleted.

## 2. Apply and verify settings

2.1 Import `protect-default-branch.json` in the repository's Settings → Rules → Rulesets. Apply it to the default branch and confirm the ruleset is active. Import `protect-tags.json` separately if tag protection is needed.

2.2 The default-branch ruleset enables **Dismiss stale pull request approvals when new commits are pushed**. When the reviewed diff changes, GitHub dismisses the old approval. Review the new changes before approving again. This setting does not by itself require an approval to merge.

2.3 After applying the ruleset, inspect the live rule and confirm stale dismissal is enabled. Verify the review evidence and required checks on the current head. Where the GitHub plan does not support rulesets or branch protection for a private repository, record that limitation and use the review status check for current-head evidence. A check only prevents merging when branch protection or a ruleset requires it.
