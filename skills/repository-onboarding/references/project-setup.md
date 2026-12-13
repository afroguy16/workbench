# GitHub Project setup

Author: Didi (Codex Agent) · Driver: Jonathan
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: blocked pull request events from bypassing the Ready and taken gate.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: clarified that GitHub may not expose every default Project workflow on every Project.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: removed the broad CLI credential request and added the signed-in browser configuration path.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: fixed the complete lifecycle, configuration inputs, and credential naming.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: documented exact event triggers and transition owners.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: clarified driver-authorized merges and the free-plan fallback.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: defined status meanings and configured integration-branch behavior.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: clarified that only Ready tickets can be taken and that rejected Backlog take attempts remove the label.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: added the Item reopened workflow to the disabled Project automations and linked GitHub's current automation references.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: made new issues start in Backlog even if they arrive with a pre-applied taken label.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: make merged ticket PRs close linked issues regardless of default-branch settings and keep checklist numbering in headings only.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: document the bootstrap issue required to link the onboarding pull request.
Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: document exact repository setting paths and immutable ticket numbering, guard against issue workflows changing pull requests, and fix bootstrap issue closure timing.
Updated 13 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: skip merged pull requests with no linked ticket so the bootstrap pull request follows its documented no-closing-keyword path.

## 1. Adoption rule

A repository adopts this package as one complete unit. Do not select individual workflows, rename statuses, change transition meanings, keep conflicting board automations, or omit required settings. Repository owner, Project owner type, Project number, ticket prefix, and the derived Actions secret name are target-specific identifiers. Credential values are secrets. None of these inputs may change package behavior.

Keep product CI, deployment, and other application-specific workflows. Reconcile conflicting ticket, pull request, or Project automation with this package before calling adoption complete. Do not weaken existing protections to make setup easier.

## 2. Project fields and built-in automation

Use one single-select field named `Status` with these exact options:

- `Backlog`
- `Ready`
- `In progress`
- `In review`
- `Done`

Do not rename, remove, or add alternative lifecycle options. The status meanings and owners are fixed:

- `Backlog`: accepted or proposed work that is not ready to start. The owner decides priority and what remains parked here.
- `Ready`: the reviewer confirms that the ticket brief is clear enough to start and moves it here. Contributors do not take tickets directly from `Backlog`.
- `In progress`: work has started. The `taken` label moves a `Ready` ticket here; the first taken sub-issue also moves its parent here.
- `In review`: a linked ticket pull request is marked ready for review.
- `Done`: the issue is closed. The issue-close workflow owns this status transition.

The `Backlog` to `Ready` decision is manual and belongs to the reviewer. Disable every built-in Project workflow that appears in the Project's Workflows list so it does not compete with repository workflows. GitHub may not expose every default workflow on every Project; if one of the following is absent, record it as unavailable and disable the others that are present:

- Auto-add to Project
- Item added to project
- Item reopened
- Item closed
- Pull request merged
- Auto-close issue
- Pull request linked to issue
- Auto-add sub-issues

Also turn off **Sync with issue status**. Repository workflows own every automated Project transition. Follow GitHub's [built-in automation guidance](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-built-in-automations) and [issue status behavior](https://docs.github.com/en/issues/tracking-your-work-with-issues/learning-about-issues/about-issue-statuses) when locating these settings.

## 3. Canonical issue and pull request lifecycle

The package tracks every issue opened in the repository. New issues are numbered with the fixed ticket prefix followed by the issue's immutable GitHub issue number, zero-padded to at least three digits, and added to the Project in `Backlog`. This uses the issue number instead of scanning existing titles for the next sequential value, so concurrent issue creation cannot allocate the same ticket number. If a new issue arrives with a pre-applied `taken` label, the workflow removes it so the Ready gate cannot be bypassed. The `taken` label is the work-start signal and moves a card from `Ready` to `In progress`. When the first sub-issue is taken, its parent moves from `Backlog` or `Ready` to `In progress`. Removing the label does not move the card back.

A ticket pull request must target the configured `WORKBENCH_INTEGRATION_BRANCH` and include a GitHub closing keyword for its linked issue, as shown in the pull request template. A draft keeps its issue in `In progress`; marking the pull request ready moves the issue to `In review`; converting it back to draft moves the issue to `In progress`. These pull request transitions apply only after the issue is already `In progress` or `In review`. If a pull request is linked while the issue is still in `Backlog`, `Ready`, or has no Status, the workflow fails visibly and leaves the Project unchanged; the reviewer must move the issue to `Ready`, then a contributor must take it before pull request status can change. A ticket pull request without a closing keyword fails visibly on its pre-merge events and leaves the Project unchanged. A merged pull request with no linked ticket is skipped, with no Project transition; this allows the one-time onboarding pull request to reference its bootstrap issue without a closing keyword. Pull requests targeting other branches, such as a release or promotion branch, are outside the ticket lifecycle and do not change ticket cards. Closing a ticket pull request without merging leaves the issue's current status unchanged. After a ticket pull request is merged into the configured integration branch, `board-status.yml` closes each linked issue that is still open; GitHub may already have closed it when the integration branch is the default branch. The issue-close workflow then moves the card to `Done`. Manually closing an issue also moves it to `Done`. Reopening an issue moves it to `In progress` if it still has the `taken` label, otherwise to `Backlog`.

GitHub `issues` events can include pull request payloads ([event reference](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#issues)), so issue workflows ignore events where `issue.pull_request` is present. Pull requests are never numbered or treated as tickets. A closing keyword that resolves to a pull request fails visibly instead of closing that pull request. The pull request workflow never checks out or runs pull request code. A closed issue is terminal for pull request status events, so an open or draft pull request cannot move its card out of `Done`.


### 3.1 Event triggers and transition owners

- `issues.opened`: `ticket-number.yml` numbers the issue, and `board-issue.yml` adds its Project card in `Backlog`. A pre-applied `taken` label is removed.
- `issues.labeled`, when the label name is `taken`: `board-taken.yml` moves a ticket from `Ready` to `In progress`. If a contributor tries to take a ticket still in `Backlog`, it removes the `taken` label and fails so the ticket can be taken again after review. When the first sub-issue is taken, its parent can move from `Backlog` or `Ready` to `In progress`.
- `issues.reopened`: `board-issue.yml` restores `In progress` when `taken` is present, otherwise `Backlog`.
- `issues.closed`: `board-issue.yml` is the sole owner of the `Done` transition. A merged ticket pull request closes a still-open linked issue through `board-status.yml`; a manual issue closure uses the same transition.
- `pull_request_target.opened`, `pull_request_target.reopened`, `pull_request_target.edited`, `pull_request_target.ready_for_review`, `pull_request_target.converted_to_draft`, and `pull_request_target.closed`: `board-status.yml` handles ticket PRs targeting the configured integration branch. It maps linked issues already in `In progress` or `In review` to the draft/review status, rejects a linked PR that would bypass the Ready/taken gate, handles closing keywords added after creation, and closes linked issues on every merged ticket PR. A merged pull request with no linked ticket is skipped. PRs targeting other branches are skipped. This workflow never checks out or runs PR code.

There is no status transition for closing a PR without merging. The issue's current status stays in place. A merged ticket PR does not directly set `Done`; the linked issue closes, then the issue-close workflow sets `Done`.

## 4. Install the complete package

Prerequisites are a target repository with a default branch, a ticket integration branch (which may be the default branch), and one GitHub Project owned by the repository user or organization. Use a local checkout and the existing Git transport for the repository. If GitHub CLI is already authenticated with permission to set repository variables, check `gh auth status` and use it. Do not ask an agent to create or persist a broad account-level CLI credential for onboarding. If CLI API access is unavailable, use the owner's paired signed-in browser for GitHub repository and Project settings, and use the repository's existing SSH access for code changes. If neither path is available, stop and ask the repository owner to grant the required access. Never copy a credential into chat, a file, or command output. Use a Workbench checkout that contains this full skill directory.

Create a local JSON configuration with exactly these keys: `ticket_prefix`, `integration_branch`, `board_owner`, `board_owner_type`, and `board_number`. The integration branch must exist and is where ticket pull requests target. `board_owner_type` is exactly `user` or `organization`; `board_number` is the positive number in the Project URL. The ticket prefix must be uppercase letters and digits beginning with a letter. The installer rejects missing or extra keys, so status names and behavior cannot be configured.

Run the installer in inspect mode:

```sh
python3 <workbench-checkout>/skills/repository-onboarding/scripts/onboard.py <target-checkout> --config <config-file>
```

Resolve every `review existing` conflict by preserving product-specific CI while bringing ticket, pull request, Project, and policy behavior into exact alignment. The installer never overwrites existing files.

Create a branch named `workbench/repository-onboarding`, then run:

```sh
python3 <workbench-checkout>/skills/repository-onboarding/scripts/onboard.py <target-checkout> --config <config-file> --apply --set-variables
```

Use `--set-variables` only when the existing GitHub CLI session is authorized to manage repository variables. Otherwise omit that flag and create the six variables in the repository owner's signed-in browser under Settings > Secrets and variables > Actions > Variables. Use the exact names below and the corresponding configured value. The derived secret name is a variable, not a credential; the token itself belongs only in the repository Actions secret.

The installer adds all seven package files under `.github` and sets these repository variables:

- `WORKBENCH_TICKET_PREFIX`: the configured ticket prefix.
- `WORKBENCH_INTEGRATION_BRANCH`: the configured ticket integration branch.
- `WORKBENCH_BOARD_OWNER`: the Project owner's login.
- `WORKBENCH_BOARD_OWNER_TYPE`: `user` or `organization`.
- `WORKBENCH_BOARD_NUMBER`: the Project number.
- `WORKBENCH_BOARD_SECRET_NAME`: derived from the repository name. Convert the repository name to uppercase, replace every character outside `A-Z` and `0-9` with `_`, trim leading and trailing underscores, prepend `REPO_` if the result does not begin with a letter, and append `_BOARD_TOKEN`.

The issue and pull request workflows do not run from the default branch until the onboarding pull request merges. Before opening that pull request, create one onboarding issue for installing the package. Title it with the configured ticket prefix and its GitHub issue number, zero-padded to at least three digits, because the ticket-number workflow is not active yet. Add the issue to the configured Project in `Backlog`. Reference the onboarding issue in the pull request without a closing keyword. `pull_request_target` runs the workflow from the base repository's default branch, not from the pull request branch ([GitHub event security guidance](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target)). The new workflows are not on the base branch yet, so they cannot process the merge event that installs them. After the onboarding pull request merges, close the onboarding issue; the now-active issue-close workflow moves its card to `Done`. Then create a separate issue for the full lifecycle smoke test.

Commit the seven files on the onboarding branch and open a pull request targeting the default branch. Merge it with squash after required checks pass and the driver authorizes the merge. Preserve unrelated application CI and deployment files. Do not merge until required checks pass and the driver explicitly authorizes the merge. Record that authorization with a native approving review only when GitHub allows the driver to review the pull request. GitHub does not let pull request authors approve their own pull requests, so when the driver is the author, record explicit driver approval in the pull request conversation; any native review required by repository settings must come from another qualified reviewer. If native review enforcement is unavailable, record explicit driver approval in the pull request conversation. A separate reviewer approval or passing checks alone never replaces the driver's authorization. Configure the Project, credential, branch protection where available, Actions policy, and merged-branch deletion below. GitHub event workflows become active from the default branch, so run the smoke test only after the setup pull request merges.

## 5. Credential and Actions setup

For an organization-owned Project, create a fine-grained personal access token. Select the organization as resource owner, only the target repository, Issues write on that repository, and Projects write on the organization. Issues write is needed so the merge workflow can close linked issues when GitHub has not already closed them.

For a user-owned Project, GitHub's documented fine-grained token permissions do not support user-owned Projects. Create a classic personal access token with `project` and `repo` scopes for a private repository, or `project` and `public_repo` scopes for a public repository. Set an expiration and rotate the token before it expires. A classic token can access all of the owner's repositories, so prefer an organization-owned Project with a repository-limited fine-grained token when that fits the account. See GitHub's [token setup and limitations](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens).

Open the repository's Settings, then Secrets and variables, then Actions. Create a repository secret whose name exactly matches the value of `WORKBENCH_BOARD_SECRET_NAME`, then paste the token directly into the secret field. Never print it, put it in configuration or a file, or commit it. Restrict its use to this repository's Actions workflows. If organization SSO authorization is required, authorize the token before testing.

Keep the default Actions token permission read-only. The ticket-number workflow requests only issue write access. Board workflows use the repository-prefixed secret and declare no extra default-token permissions. Verify that the token can read an issue and perform the Project query and update. A missing secret, insufficient token permission, or failed Project query must produce a failed workflow run, not a silent success.

The lifecycle is identical for public and private repositories. Public repositories may have a GitHub Actions event policy that blocks `pull_request_target`. Open Settings > Actions > Policies and explicitly permit that event. The pull request workflow never checks out, builds, or runs untrusted pull request code. Verify that organization or enterprise policy also permits the event. Read GitHub's [secure use guidance for pull_request_target](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target), [workflow execution policy guidance](https://docs.github.com/en/actions/how-tos/administer/control-workflow-execution), [fine-grained token permissions](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens), and [Project API guidance](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-api-to-manage-projects).

## 6. Repository protections and branch behavior

Apply the [default-branch ruleset template](../../../rulesets/protect-default-branch.json) where the repository's GitHub plan supports rulesets. Add every CI check required to validate changes, using the exact check names shown in the repository's runs. The ruleset requires pull requests, allows squash merges only, requires one approving review, approval of the latest push by someone other than the pusher, resolved review conversations, and blocks default-branch deletion and force pushes. Protect the configured integration branch with the same checks and review rules when it differs from the default branch; if they are the same, configure one ruleset. The driver separately authorizes every merge. A native approving review records the driver's authorization only when GitHub allows the driver to review the pull request. Pull request authors cannot approve their own pull requests, so a driver who authored the pull request must record explicit approval in its conversation; any native review required by the ruleset must come from another qualified reviewer. When native review enforcement is unavailable, record explicit driver approval in the pull request conversation. A separate reviewer approval or passing checks never replaces driver authorization. Record whether authorization was a native approving review or an explicit pull request comment, and record any required independent review separately. Check names are repository-specific identifiers, not permission to omit a failing required check. Do not treat an empty check list as protected CI.

Under Settings > General > Pull Requests, allow squash merging only, disable merge commits and rebase merging ([GitHub merge-method settings](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/configuring-commit-merging-for-pull-requests)), and select Automatically delete head branches ([GitHub branch-deletion setting](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-the-automatic-deletion-of-branches)). These repository settings keep the canonical merge method and branch cleanup in effect even when the plan does not support branch rulesets. Under Settings > Actions > General > Workflow permissions, select read access for contents and packages ([GitHub Actions settings](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository)). The workflows grant only the extra permissions they need. Ticket PRs target the configured integration branch. Protect both the default and integration branches when they differ; release or promotion PRs into the default branch do not change ticket cards. Preserve existing Actions allowlists and add only what these workflows require. If the plan prevents GitHub from enforcing the driver's approval, use the explicit approval fallback above and state that the gate is process-enforced rather than GitHub-enforced; do not claim that an unavailable protection is active.

## 7. Verification and failure diagnosis

Merge the complete setup through the required pull request process before smoke testing. Confirm all of the following in a real issue and linked pull request:

- After the onboarding pull request merges, its no-closing-keyword event is skipped; closing the bootstrap issue then moves its card from `Backlog` to `Done`. Opening a separate test issue adds its canonical ticket prefix and creates a `Backlog` card.
- Attempting to add `taken` while a ticket is in `Backlog` fails and removes the label. The reviewer moves the clear ticket to `Ready`. Opening a linked draft PR before the ticket is taken fails visibly and leaves it in `Ready`; close that PR without merging. Applying `taken` then moves the card to `In progress`.
- Opening a linked draft pull request leaves the card `In progress`. Adding the `taken` label to that pull request leaves the ticket card unchanged.
- Marking the pull request ready moves the card to `In review`.
- Converting it to draft returns the card to `In progress`.
- Squash-merging into the configured integration branch closes the linked issue and moves the card to `Done`, whether or not GitHub auto-closes linked issues on the default branch.
- Manually closing an issue moves it to `Done`; reopening it restores `Backlog` or `In progress` based on `taken`.
- The driver's merge authorization is recorded, required CI checks pass, and the merged head branch is deleted. Use a native approving review only when GitHub allows the driver to review the pull request; otherwise retain explicit driver approval in the pull request conversation. Satisfy and record any separate native review requirement.

Record issue, pull request, Project item, workflow run, and branch-deletion evidence. Check each run's event, workflow file from the default branch, permissions, and logs. A missing Project or Status field, missing issue card, missing secret, insufficient token permission, blocked event policy, missing closing keyword on a ticket PR, or ticket PR targeting another branch must fail visibly or be called out as an incomplete setup. A PR targeting a non-integration branch without a ticket link is a release/promotion PR and is skipped by ticket-board automation. Do not log or publish secret values. A file-copy check alone does not prove adoption.
