# Reusable reviewer app

Author: Ola (Codex Agent) · Driver: Jonathan
Updated 30 Dec 2026 by Ebi (CoS Agent) · Driver: Jonathan: require agent role instead of harness/runtime in review signatures.

Updated 15 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: document automatic refresh of original gate runs.
Updated 26 Dec 2026 by Tolu · Driver: Ola: add token refresh validation and new-repository onboarding steps (#104).

## 1. Purpose

Workbench's reviewer app supplies a visible GitHub action identity for native pull request reviews. Each adopting repository also installs the Workbench review status workflow. The app identity is a tool, not an internal role. Agents decide the review verdict. Publish official review comments, approvals and change requests through Clad. Ordinary issue discussion and standalone test comments remain available to agents.

## 2. App permissions and installation

Install **Clad by Workbench**, the shared reviewer GitHub App, on the adopting account. Select only repositories that use the Workbench review standard. Verify the installation lists metadata read and pull requests read and write, with no contents write or administration permission.

Grant only the repository permissions needed to read pull requests and write pull request reviews. Subscribe to pull request events only if a hosted receiver needs them. Do not grant contents write, checks write, or administration permissions. Do not give the app branch, commit, or merge operations.

Store the app ID, private key, and installation configuration only in the approved secret store. Never commit credentials. The review client must submit reviews on the exact head SHA and include machine-readable reviewer role, agent, and driver attribution. The review body must begin with a visible `Author: <Name> (<Role> Agent) · Driver: <driver>` signature matching the supplied agent and driver, naming the agent's role rather than its harness or runtime.

### New private repository checklist

Before a reviewer publishes the first Clad review for a new private repository:

1. Install **Clad by Workbench** on the repository owner's GitHub account or organization.
2. In the app installation settings, enable the target repository. Installing Clad on the account without selecting the repository is not sufficient.
3. Confirm the installation grants metadata read and pull requests read and write, with no contents write or administration permission.
4. Validate that the approved token source can issue a token scoped to only the target repository. The publishing helper reports the repository and this installation step if GitHub returns HTTP 422.
5. Keep the app ID, private key, and token in the approved secret store; do not copy them into a project repository, issue, pull request, or chat.

Updated 15 Dec 2026 by Codex Agent · Driver: GB: require a Clad approval for the current head in the status check.

## 3. Review status check

Install `.github/workflows/review-status-gate.yml` and `.github/scripts/review-status-gate.js` in the adopting repository. The workflow re-reads the pull request's full review history after review events and pull request updates.

The **Review evidence gate** accepts an approval only from the Clad bot with matching reviewer attribution and native APPROVED state. The client requires the verdict to match the native review event.

The check is named **Review status gate**. It requires a native Clad approval on the current head and fails while a change request is active. A push invalidates approval of the previous head. A later approval from the same reviewer on the current head clears that reviewer's request; dismissal also clears it. An approval from another reviewer or on an older head does not clear it.

In repository rulesets or branch protection, require **Review status gate** as a status check. A red check is visible without that setting; requiring it is what blocks merge. Keep the driver's merge authority in place.

## 4. Verify

Open a disposable test pull request and verify these states:

- No current Clad approval: check fails, including after a new commit is pushed.
- One active change request: check fails.
- Dismissed request: check passes only with current Clad approval and no other request remaining.
- Same reviewer approves the current head: check passes if no other request remains.
- Another reviewer approves, or approval targets an older head: check remains failed.

Confirm the merge box blocks the red required check. GitHub may show a ruleset without enforcing it on a private repository under a free plan. If the settings page reports that limitation, record it and retain the driver's explicit merge authorization. Do not claim merge protection based on the red check alone.

A live disposable private-repository test confirmed that Clad submitted a native change request, the check failed, and a later approval from Clad on the same head made the check pass. The repository reported that its plan could not enforce rulesets, so merge blocking was not verified there.


## 5. Submit a review

Use `.github/scripts/submit-review-as-app.js` from a trusted Workbench checkout with Node 20 or later. This is the single documented publisher path. Supply `REVIEWER_INSTALLATION_TOKEN` from the approved secret store for a repository-scoped installation token, or supply `REVIEWER_APP_ID`, `REVIEWER_INSTALLATION_ID` and `REVIEWER_APP_PRIVATE_KEY` to mint one. Before publishing, the client validates that the token covers exactly the target repository. If a supplied token is expired, it mints and validates a replacement when app credentials are available; it rejects a broader or mismatched token without retrying. Token values remain in memory and are not printed. If GitHub returns HTTP 422 while issuing a token, the client names the target repository and instructs the operator to install Clad and enable that repository. Supply `REPOSITORY_OWNER`, `REPOSITORY_NAME`, `PR_NUMBER`, `EXPECTED_HEAD_SHA`, `REVIEW_EVENT`, `REVIEW_BODY`, `REVIEWER_ROLE`, `REVIEWER_AGENT` and `REVIEW_DRIVER` for the review. Begin the review body with the matching author and driver signature, followed by the base and head SHAs, before running the script with Node. The client rejects missing or mismatched signatures before contacting GitHub. It checks the current head and submits the native review with structured attribution. For line findings, supply optional `REVIEW_COMMENTS` as a JSON array of `{path, line, side, body}` objects. Each body starts with the matching author and driver line. The [Clad skill](../skills/clad/SKILL.md) explains the publishing workflow.

GitHub Actions secrets are available only to authorized workflow runs and cannot be read back by an agent. If the review client runs outside Actions, use an approved secret injector or have the trusted operator publish the reviewer's signed record. Keep the app private key in the trusted review tool's secret store. Do not copy it into untrusted pull request workflows. Install Clad on the selected repository before using the client. Verify the app's permissions and installation in GitHub settings.

## 6. Refresh original gate runs

Install `.github/workflows/refresh-review-gates.yml` and `.github/scripts/refresh-review-gates.js` alongside the two gate workflows. The gate workflows run on pull request events. Review and pull request comment changes invoke the refresh workflow, which reruns the original current-head gate runs so their existing check results update.

The refresh job needs Actions write, pull requests read and contents read. It checks the current open pull request and selects only its matching pull request runs for the two named workflows. It runs code from the trusted base commit and never checks out the pull request head. The job reports an error if a matching run is unavailable or GitHub rejects the rerun. Updates are serialized per pull request.

GitHub loads issue-comment workflows from the default branch. Install the workflow on the default branch and the script on each target base branch before relying on comment refresh. Repositories that restrict the Actions token or use read-only fork events must verify the refresh job's permissions.

To verify, open a disposable pull request and observe the original gate failures. Submit the required Clad review and signed test evidence. Confirm the refresh job reruns the original gate run IDs with an increased attempt number and that the checks pass on the same head. Push a new commit and confirm the old approval no longer passes. Check the refresh job logs if a rerun is rejected.
