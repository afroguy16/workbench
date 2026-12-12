---
name: repository-onboarding
description: Bring a new or existing GitHub repository under Workbench policies and shared issue, pull request, and Project automations; use when asked to set up or audit a repository's Workbench workflow.
---

# Repository onboarding

Author: Didi (Codex Agent) · Driver: Jonathan
Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: made Project issue intake and completion runnable through repository workflows.

## 1. Inspect

Open the [Workbench onboarding path](https://github.com/afroguy16/workbench/blob/main/README.md) and [policy trigger table](https://github.com/afroguy16/workbench/blob/main/policies/README.md) through the available GitHub or web tool. A full Workbench checkout is not required, but install this entire skill directory so its templates and script are available. Inspect the target repository's instructions, issue and pull request templates, workflows, Project, branch rules, checks, and existing credentials. Identify what already works and what is missing. Keep application-specific CI and deployment steps in the target repository. Check whether its `AGENTS.md` and contributor instructions point agents to the [Workbench policies](https://github.com/afroguy16/workbench/tree/main/policies).

## 2. Configure

Read [GitHub Project setup](references/project-setup.md) when creating or changing the board and its workflows.

Use the [private repository Project automation guide](../../docs/howtos/private-project-automation.md) for a reusable settings map, token boundary, event lifecycle, and live verification checklist.

The shared workflow templates are in [assets/workflows](assets/workflows). They need the repository variables `WORKBENCH_TICKET_PREFIX`, `WORKBENCH_BOARD_OWNER`, `WORKBENCH_BOARD_OWNER_TYPE`, `WORKBENCH_BOARD_NUMBER`, `WORKBENCH_BOARD_BACKLOG`, `WORKBENCH_BOARD_READY`, `WORKBENCH_BOARD_IN_PROGRESS`, `WORKBENCH_BOARD_IN_REVIEW`, and `WORKBENCH_BOARD_DONE`. Set the optional `WORKBENCH_BOARD_INTAKE_LABEL` to number and add only issues carrying that label; leave it unset to admit all new issues. For a public repository with community reports, choose a label for accepted work so reports stay unnumbered and off the Project until accepted. Board workflows need a `BOARD_TOKEN` secret authorized to read issues and update the chosen Project. Find these values from the actual repository and Project. Never put the token in a file or response.

Create a local JSON configuration with `ticket_prefix`, `board_owner`, `board_owner_type` (`user` or `organization`), `board_number`, `backlog`, `ready`, `in_progress`, `in_review`, `done`, and optional `intake_label`. Run `python3 <installed-skill-dir>/scripts/onboard.py <repo> --config <config.json>` to inspect, then add `--apply` to copy missing files. For a local-only preflight with no Project, use clearly fictional configuration values and do not set GitHub variables; that checks file installation only. Add `--set-variables` when the `gh` login can administer repository variables. The script never overwrites an existing file; inspect any `review existing` result before changing it. The JSON file contains no credential. Existing workflows require inspection before replacement. Add a short Workbench policy pointer to the target repository instructions, keeping product and operating facts local. Configure the secret, required checks, and branch rules through the available GitHub interface. The installed issue workflow adds eligible issues to the Project and sets Backlog and Done through GitHub's Project API. Inspect and disable any built-in Project workflows that would duplicate these transitions. Use the [Workbench ruleset examples](https://github.com/afroguy16/workbench/tree/main/rulesets) as a starting point, then require checks that actually run in the target repository. Install the files through a reviewed pull request into the repository default branch. GitHub event workflows become active from that branch, so run the smoke issue only after the setup pull request merges. For a new repository, create or select its Project first; use its actual owner, number, and Status options in the JSON configuration. For an existing repository, follow [existing repository reconciliation](references/existing-repository.md) before editing a file marked `review existing`. Report any setting that the available account cannot change, with the exact owner action needed.

## 3. Verify

Use a real issue and linked pull request. Confirm ticket number, Project card, `taken` move, draft PR status, review status, checks, merge, issue closure, and Done. Record evidence for each step. For a disposable evaluation, use an isolated test account or repository-scoped access. Do not request broad deletion permission for an account that owns unrelated repositories. Record the evidence before cleanup; the repository owner can delete the test repo if the agent has no narrow deletion access. A local file-copy check is a preflight only; the evaluation passes only when the GitHub events and Project transitions are observed.
