# GitHub Project setup

Author: Didi (Codex Agent) · Driver: Jonathan

Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: clarified that the smoke issue verifies onboarding setup, not the blind onboarding evaluation.
Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: generalized credential guidance and marked public-repository onboarding unsupported.

## 1. Board

Create or select a Project owned by the repository user or organization. Use one single-select Status field with options for Backlog, Ready, In progress, In review, and Done. The names can differ, but each must match the value placed in the repository variables. Record the Project owner type, owner login, and number in the local onboarding configuration.

## 2. Built-in workflows

In the Project's Workflows menu, enable Auto-add to project for the target repository with an issue filter. Enable Item added to project to set the initial Backlog status. Enable Item closed to set Done. Inspect an existing Project's workflows before changing them, and confirm the actual option names. GitHub documents [auto-add](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/adding-items-automatically) and [built-in automations](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-built-in-automations).

Auto-add applies to issues created or updated after the workflow is enabled. It does not backfill older matching issues. For onboarding smoke verification, create the smoke issue after enabling auto-add.

## 3. Token and event policy

Store a credential with Project write access and repository issue read access as the repository secret `BOARD_TOKEN`. For an organization Project, prefer a GitHub App installed only for the organization that owns the target Project or a fine-grained token whose resource owner is that organization. GitHub documents [GitHub App Project access](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/automating-projects-using-actions) and [organization Project permissions for fine-grained tokens](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens). A classic token with `project` and `repo` scopes is broad across repositories the user can access, so do not use it as the default when setting up a new Project. Never store a credential in the configuration JSON or a commit. Verify that the chosen credential can run this template's GraphQL Project query and mutation before treating the board automation as working.

The board-status template uses `pull_request_target` without checking out or running pull request code. Public-repository onboarding is outside this skill's supported scope. Do not use this setup as public-repository support; that needs a separately designed and reviewed path.

## 4. Verification order

Merge the setup files into the default branch. Then create a new issue, check its ticket number and Backlog card, add the taken label, and check In progress. Open a linked draft pull request and check In progress, mark it ready and check In review, then merge and confirm the issue closes and reaches Done. Capture the issue, Project item, workflow run, and pull request links.
