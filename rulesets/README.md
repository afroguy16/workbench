# Rulesets

Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require the description and review evidence gates plus conversation resolution.

## 1. What these are

1.1 The exported settings that protect this repository's default branch and tags. They can be imported into another repository from its Rulesets settings page.

1.2 `protect-default-branch.json` requires a pull request and passing **PR description gate** and **Review evidence gate** checks for every change to the default branch. The description gate checks the required PR body and ticket criteria before review. The evidence gate checks the reviewer record, test evidence, and resolved conversations before merge. The ruleset also blocks deletions and force pushes.

1.3 `protect-tags.json` stops any tag from being moved, updated or deleted.
