# GitHub Project setup

Author: Didi (Codex Agent) · Driver: Jonathan
Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: assigned issue intake and completion to repository workflows.

## 1. Board

Create or select a Project owned by the repository user or organization. Use one single-select Status field with options for Backlog, Ready, In progress, In review, and Done. The names can differ, but each must match the value placed in the repository variables. Record the Project owner type, owner login, and number in the local onboarding configuration.

## 2. Issue lifecycle workflow

Install [board-issue.yml](../assets/workflows/board-issue.yml) on the repository default branch. It uses GitHub's [Project item API](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-api-to-manage-projects) to add eligible issues and set Backlog, then set Done when a tracked issue closes. An unset `WORKBENCH_BOARD_INTAKE_LABEL` admits all new issues. Set a label when only accepted issues should become work tickets: the ticket-number workflow numbers them and the board workflow adds them when opened or when the label is later applied. A closed issue without a card is left alone. This makes repository onboarding executable through GitHub APIs without asking an operator to configure Project workflows in the UI.

Inspect the Project's existing [built-in automations](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-built-in-automations) before installation. If Auto-add, Item added, or Item closed already performs the same transition, disable the duplicate or reconcile the existing behavior before installing this workflow. The repository workflow does not backfill older issues; create the smoke issue after the setup PR reaches the default branch.

## 3. Token and event policy

Store a credential with Project write access and repository issue read access as the repository secret `BOARD_TOKEN`. For an organization Project, prefer a GitHub App installed only for the evaluation organization or a fine-grained token whose resource owner is that organization. GitHub documents [GitHub App Project access](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/automating-projects-using-actions) and [organization Project permissions for fine-grained tokens](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens). A classic token with `project` and `repo` scopes is broad across repositories the user can access, so do not use it as the default for an isolated evaluation. Never store a credential in the configuration JSON or a commit. Verify that the chosen credential can run this template's GraphQL Project query and mutation before treating the board automation as working.

The board-status template uses `pull_request_target` without checking out or running pull request code. For a public repository, inspect its Actions event policy before relying on this trigger: GitHub's [event policy documentation](https://docs.github.com/en/actions/how-tos/administer/control-workflow-execution) describes restrictions on `pull_request_target`. If the event is blocked, the setup is incomplete and the evaluation fails until the repository owner enables a suitable event policy or the board workflow is adapted to an allowed trigger.

## 4. Verification order

Merge the setup files into the default branch. Then create a new eligible issue, check its ticket number and Backlog card, add the taken label, and check In progress. Open a linked draft pull request and check In progress, mark it ready and check In review, then merge and confirm the issue closes and reaches Done. Capture the issue, Project item, workflow run, and pull request links. If an intake label is configured, also open an issue without that label and confirm it stays off the Project.
