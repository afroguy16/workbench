# Rulesets

## 1. What these are

1.1 The exported settings that protect this repository's default branch and tags. They can be imported into another repository from its Rulesets settings page.

1.2 `protect-default-branch.json` requires a pull request, one independent approval, approval of the latest push by someone other than the pusher, and resolved review conversations. It also blocks deletions and force pushes.

1.3 Before applying the ruleset, add every CI check required to validate changes in that repository. Check names are repository-specific identifiers; the requirement to enforce all applicable checks is universal. Do not treat an empty check list as protected CI.


1.4 `protect-tags.json` stops any tag from being moved, updated or deleted.
