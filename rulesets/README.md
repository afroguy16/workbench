# Rulesets

## 1. What these are

1.1 The exported settings that protect this repository's default branch and tags. They can be imported into another repository from its Rulesets settings page.

1.2 `protect-default-branch.json` requires a pull request and one approving review, approval of the latest push by someone other than the pusher, and resolved review conversations. For Workbench, the driver provides the approving review; that is the merge authorization. When GitHub cannot enforce native approval on the repository's plan, follow the explicit driver approval fallback in [GitHub Project setup](../skills/repository-onboarding/references/project-setup.md). The ruleset also blocks deletions and force pushes.

1.3 Before applying the ruleset, add every CI check required to validate changes in that repository. Check names are repository-specific identifiers; the requirement to enforce all applicable checks is universal. Do not treat an empty check list as protected CI.


1.4 `protect-tags.json` stops any tag from being moved, updated or deleted.
