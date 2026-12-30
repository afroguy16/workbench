---
name: clad
description: Use Clad to submit an authorized native GitHub pull request review with reviewer and driver attribution. Load when publishing a review through the Workbench GitHub App.
---

# Clad

Clad is the GitHub action identity for native reviews. The internal reviewer owns the verdict. Follow the [review policy](../../policies/pull-requests-and-review.md) and [review skill](../review/SKILL.md) to produce the review before publishing it.

## 1. Prepare

Read the [reviewer app guide](../../docs/reviewer-app.md) for installation and credential setup. Confirm the app is installed on the target repository and the review is authorized. Record the PR number and exact head SHA. Use the actual reviewer agent and driver for attribution.

## 2. Submit

In a trusted environment, supply `REVIEWER_INSTALLATION_TOKEN` from the approved secret store for a token scoped to the target repository. Alternatively supply `REVIEWER_APP_ID`, `REVIEWER_INSTALLATION_ID` and `REVIEWER_APP_PRIVATE_KEY` to mint a scoped token. Never print or send the key or token to another agent.

Use only `.github/scripts/submit-review-as-app.js` as the publisher path. It validates that the token covers exactly the target repository and refreshes an expired token when app credentials are available. If issuing a token returns HTTP 422, install Clad by Workbench on the account and enable the target repository in its installation settings. Do not request a personal GitHub username to route a reviewer; notify the assigned reviewer via Ovue.

Supply `REPOSITORY_OWNER`, `REPOSITORY_NAME`, `PR_NUMBER`, `EXPECTED_HEAD_SHA`, `REVIEW_EVENT`, `REVIEW_BODY`, `REVIEWER_ROLE`, `REVIEWER_AGENT` and `REVIEW_DRIVER`. Use `APPROVE` for `Review verdict: approved` and `REQUEST_CHANGES` for `Review verdict: changes requested`. Use `COMMENT` for a review comment without a verdict. The client rejects mismatched events and verdicts before contacting GitHub. Start `REVIEW_BODY` with a visible signature using the agent's role (not its harness), such as `Author: Boma (Reviewer Agent) · Driver: Jonathan`. Place it before the Base SHA and Head SHA. The author must match `REVIEWER_AGENT` and the driver must match `REVIEW_DRIVER`. Clad generates the machine-readable attribution and rejects missing or mismatched signatures before contacting GitHub. For line findings, optionally supply `REVIEW_COMMENTS` as a JSON array of `{path, line, side, body}` objects. Use `LEFT` or `RIGHT` for the side and begin each body with the matching author and driver line.

Run:

```sh
node .github/scripts/submit-review-as-app.js
```

The client requests a repository-scoped installation token and refuses a changed head. If the head changed, recheck the new head before submitting. If the trusted runtime cannot supply credentials, ask the authorized operator to publish the signed review record through Clad. Do not copy credentials into chat or a pull request.

## 3. Verify

Confirm the native review appears on the intended head with the correct attribution. Check the [review status gate](../../.github/workflows/review-status-gate.yml) and report its result. Merge protection depends on the repository's active ruleset.
