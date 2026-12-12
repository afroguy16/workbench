# GitHub Project setup

Author: Didi (Codex Agent) · Driver: Jonathan
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: made adoption all-or-nothing and fixed the lifecycle contract.

## 1. Adoption rule

A repository adopts this package as one complete unit. Do not select individual workflows, rename statuses, change transition meanings, keep conflicting board automations, or omit required settings. Repository owner, Project owner type, Project number, and ticket prefix are target identifiers. Credential values are secrets. None of these inputs may change the package behavior.

Keep product CI, deployment, and other application-specific workflows. Reconcile conflicting ticket, pull request, or Project automation with this package before calling adoption complete. Do not weaken existing protections to make setup easier.

## 2. Project fields and built-in automation

Use one single-select field named `Status` with these exact options:

- `Backlog`
- `Ready`
- `In progress`
- `In review`
- `Done`

Do not rename, remove, reorder to imply different meanings, or add alternative lifecycle options. Set each Project built-in automation below to Off. Repository workflows are the sole owner of these transitions.

- Auto-add to Project
- Item added
- Item closed
- Pull request merged
- Auto-close issue
- Pull request linked to issue
- Auto-add sub-issues
- Item status sync

## 3. Canonical issue and pull request lifecycle

The package tracks every issue opened in the repository. New issues are numbered with the fixed ticket prefix followed by the issue's immutable GitHub issue number, zero-padded to at least three digits, and added to the Project in `Backlog`. This stable ID avoids collisions when issue events run concurrently. The `taken` label is the work-start signal and moves a card from `Backlog` or `Ready` to `In progress`. Removing the label does not move it back. A parent issue also moves to `In progress` when its first sub-issue is taken.

A linked draft pull request keeps its issue in `In progress`. Marking it ready for review moves the issue to `In review`; converting it back to draft moves it to `In progress`. Closing a pull request without merging leaves the issue's current status unchanged. Merging a pull request into the repository default branch moves linked issue cards to `Done`; GitHub closes issues named by a closing keyword in the pull request body. Manually closing an issue also moves it to `Done`. Reopening an issue moves it to `In progress` if it still has the `taken` label, otherwise to `Backlog`.

All pull requests must target the repository default branch. Use a GitHub closing keyword such as `Closes #123` in the pull request body. The pull request template provides this field. Do not use another integration branch for the canonical merge lifecycle.

## 4. Install and configure the complete package

Install every file under [assets](../assets) and the installer under [scripts](../scripts). Run the installer in inspect mode first. Resolve every `review existing` conflict by preserving product-specific CI while bringing ticket, pull request, Project, and policy behavior into exact alignment. The installer does not overwrite existing files.

Create or select one Project, then set the exact Status options in section 2. Supply only these target identifiers to the installer configuration: ticket prefix, Project owner login, whether the owner is a user or organization, and Project number. Do not configure status names or optional intake behavior.

Set the repository Actions secret `WORKBENCH_BOARD_TOKEN`. For an organization-owned Project, use a fine-grained token limited to the target repository with Issues read and Projects write where the account supports those permissions. For a user-owned Project, GitHub's documented fine-grained Project permissions do not cover the user-owned Project API; use a classic personal access token with `project` plus `repo` for a private repository or `public_repo` for a public repository, and keep it only in this repository secret. Classic-token scopes can reach more of the owner's resources, so prefer an organization-owned Project with a repository-limited fine-grained token when that fits the account. In either case, verify the token can read the issue and perform the Project query and update before declaring setup complete. Never put a credential in configuration, a file, command output, or a commit.

Keep the default Actions token permission read-only. The ticket-number workflow explicitly requests only issue write access. Board workflows use the named secret and declare no extra default-token permissions.

## 5. Visibility and Actions security

The lifecycle is the same for public and private repositories. Private repositories need a token that can read the private issue. Public repositories still use the same secret and Project permissions.

The pull request status workflow uses `pull_request_target` because it must read pull request metadata and use the Project secret. It never checks out, builds, or runs pull request code. For a public repository, GitHub's default Actions event policy blocks `pull_request_target` unless an applicable policy permits it. Configure that event policy explicitly, or adoption is incomplete. Keep the workflow's no-checkout/no-untrusted-code boundary. Also verify that any organization or enterprise policy permits the event.

Read GitHub's [secure use guidance for pull_request_target](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target), [workflow execution policy guidance](https://docs.github.com/en/actions/how-tos/administer/control-workflow-execution), [fine-grained token permissions](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens), and [Project API guidance](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-api-to-manage-projects).

## 6. Repository protections and branch behavior

Apply the [default-branch ruleset template](../../../rulesets/protect-default-branch.json). Add every CI check required to validate changes, using the exact check names shown in the repository's runs. The ruleset requires pull requests, one independent approval, approval of the latest push by someone other than the pusher, resolved review conversations, and blocks default-branch deletion and force pushes. Do not weaken stronger existing rules. Names are repository-specific identifiers, not permission to omit a failing required check.

In repository settings, keep the default workflow token read-only and enable automatic deletion of merged branches. Set the default branch as the only integration target. Preserve existing Actions allowlists and add only what these workflows require. For a public repository, open Settings > Actions > Policies and explicitly permit `pull_request_target` in the workflow execution policy as described in section 5.

Keep the default workflow token read-only, allow only the Actions required by the repository, and enable automatic deletion of merged branches. If account plan or organization policy cannot enforce any required protection, record that as an adoption blocker; do not describe the repository as fully adopted until the owner resolves it.

## 7. Verification and failure diagnosis

Merge the complete setup through the required pull request process before smoke testing. Confirm all of the following in a real issue and linked pull request:

1. Opening an issue adds its canonical ticket prefix and creates a `Backlog` card.
2. Applying `taken` moves the card to `In progress`.
3. Opening a linked draft pull request leaves the card `In progress`.
4. Marking the pull request ready moves the card to `In review`.
5. Converting it to draft returns the card to `In progress`.
6. Merging into the default branch closes the linked issue and moves the card to `Done`.
7. Manually closing an issue moves it to `Done`; reopening it restores `Backlog` or `In progress` based on `taken`.
8. Required CI checks pass, and the merged head branch is deleted.

Record issue, pull request, Project item, workflow run, and branch-deletion evidence. Check each run's event, workflow file from the default branch, permissions, and logs. A missing Project or Status field, missing secret, insufficient token permission, blocked event policy, or non-default PR base must fail visibly or be called out as an incomplete setup. Do not log or publish secret values. A file-copy check alone does not prove adoption.
