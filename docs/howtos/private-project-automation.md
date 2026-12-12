# Private repository Project automation

Author: Ola (Codex Agent) · Driver: Jonathan

Use this guide to configure GitHub issue and Project status automation in a private repository. Replace the placeholders with values from the repository and Project being onboarded. This guide contains no project-specific credentials, issue data, or run identifiers.

## 1. Choose the lifecycle

Use one single-select Project field named `Status`. A practical set of values is:

| Status | Meaning |
| --- | --- |
| Backlog | New accepted work |
| Ready | Work accepted and available |
| In progress | A ticket is being worked |
| In review | A linked pull request is ready for review |
| Done | The issue is complete |

Decide which transitions belong to GitHub Project's built-in workflows and which belong to repository Actions. Avoid two automations trying to set the same transition.

A common split is:

| Trigger | Owner | Result |
| --- | --- | --- |
| A new issue is opened | Project auto-add workflow | Add the issue to the Project in Backlog |
| A ticket receives the `taken` label | Repository issue workflow | Move it from Backlog or Ready to In progress |
| A linked draft PR opens or returns to draft | Repository PR workflow | Keep the issue In progress |
| A linked PR becomes ready | Repository PR workflow | Move the issue to In review |
| A linked PR merges into the default branch | Repository setting and Project workflow | Close the issue and move its item to Done |

## 2. Configure repository settings

1. In **Settings → General**, set the repository visibility and default branch. The branch containing the workflows must be the default branch before event tests begin.
2. In **Settings → General → Pull Requests**, enable automatic deletion of merged head branches if that is the team's policy.
3. In **Settings → General → Issues**, enable automatic closure of linked issues when pull requests merge into the default branch.
4. In **Settings → Actions → General**, allow the required actions. Keep fork pull request workflows disabled when they are not needed. Keep default `GITHUB_TOKEN` permissions read-only unless a workflow requires more.
5. In **Settings → Branches**, add rules for the branches that receive work. Require only checks that actually run. Record if no checks are required, so a green check is not mistaken for a merge gate.

See GitHub's guides for [Actions permissions](https://docs.github.com/en/actions/security-for-github-actions/security-guides/automatic-token-authentication), [workflow execution policies](https://docs.github.com/en/actions/how-tos/administering-github-actions/disable-or-limit-github-actions), and [pull request branch protection](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches).

## 3. Configure the Project

1. Create or select a Project owned by the repository user or organization. Link the private repository to the Project.
2. Add a single-select field named `Status` and record its actual option names. The workflow's configured values must match those names exactly.
3. Configure Project auto-add to include the intended new issues in the backlog status.
4. Configure the Project's item-closed workflow to move a closed issue to Done.
5. Confirm whether an issue is added and moved by built-in Project automation before adding repository automation for the same transition.

GitHub's [Project API guide](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-api-to-manage-projects) and [built-in automation guide](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-built-in-automations) describe the Project controls.

## 4. Add repository workflows

Keep issue and pull request event handlers in separate workflow files. Put them on the repository's default branch before running a live test.

### 4.1 Taking a ticket

Use the `issues:labeled` event and run only when the changed label is `taken`. Find the issue's Project card and move it to In progress only when its current status is Backlog or Ready. Leave In progress, In review, and Done unchanged. If parent issues are part of the team's workflow, define and test the parent rule separately. Removing the label should not silently move work backward.

### 4.2 Pull request status

Use `pull_request_target` for `opened`, `reopened`, `ready_for_review`, and `converted_to_draft`. Parse a GitHub closing reference from the PR body to identify the linked issue. Require same-repository PRs and the intended base branch. Do not check out or execute PR code in this privileged workflow.

- A linked draft PR moves the issue to In progress.
- A linked ready PR moves it to In review.
- Converting the PR back to draft returns the issue to In progress.
- Events for unrelated base branches, forks, or PRs without an issue reference should be skipped or fail with a clear message, according to the agreed policy.

See GitHub's [`pull_request_target` security guidance](https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions#keeping-your-github-actions-and-workflows-secure).

### 4.3 Credential

Store the credential as a repository Actions secret, for example `BOARD_TOKEN`. Never place its value in a workflow file, issue, pull request, artifact, or log.

A classic personal access token that must access both a private repository's issues and a user-owned Project may require the `repo` and `project` scopes. The classic `repo` scope grants broad access across the owner's repositories, so treat it as a deliberate tradeoff. The `project` scope grants access to user and organization Projects. A token used for repository and Project API calls must be able to resolve the same private issue node in both contexts. Test the exact credential against the required read and update operations before relying on it. See GitHub's [classic token scopes](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/scopes-for-oauth-apps).

For an organization-owned Project, check the current [fine-grained token permission requirements](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens) and GitHub App support before choosing a narrower credential. Do not assume that a token which can read the repository can also access a user-owned Project.

## 5. Verify the lifecycle

After the workflow files reach the default branch, use an isolated disposable issue and a same-repository PR. Record the issue, PR, Actions run, Project card status, and final branch state for every step.

- [ ] T1: Open a new issue. Confirm the Project automatically adds it in Backlog.
- [ ] T2: Add the `taken` label. Confirm the card moves to In progress.
- [ ] T3: Open a linked draft PR into the configured base branch. Confirm the card stays In progress.
- [ ] T4: Mark the PR ready. Confirm the card moves to In review.
- [ ] T5: Convert it back to draft. Confirm the card returns to In progress.
- [ ] T6: Mark it ready again and merge it. Confirm the linked issue closes and its card moves to Done.
- [ ] T7: Confirm GitHub deletes the merged PR branch.
- [ ] T8: Compare all open repository issues with the Project and confirm none is missing.
- [ ] T9: Capture the evidence, then clean up only the isolated disposable resources.

A successful workflow run alone does not prove the rendered Project card changed. Verify both the run log and the card. Record manual corrections separately from automation results.
