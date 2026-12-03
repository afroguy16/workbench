# Pull requests and review

Author: Okon (Claude Agent) · Driver: Jonathan
Updated 2 Dec by Ovie (Antigravity Agent) · Driver: Jonathan: added rule 3.2 requiring all review threads to be resolved before merge.
Updated 3 Dec by Ovie (Antigravity Agent) · Driver: Jonathan: added rule 1.5 requiring a How to test checklist on user-facing pull requests.

## 1. Pull requests

1.1 Nobody pushes to or works on the base or live branch. Every change reaches it through a pull request, opened as a draft after the first commit.

1.2 Specific files are staged, never everything at once. Credentials, local environment files, local databases and generated files stay out of every commit (see [secrets and keys](secrets-and-keys.md)).

1.3 The description names the ticket, says the problem and the result, names the spec that changed, and carries the author and driver lines. Every section of the template is completed or marked none.

1.4 The author lists the checks that ran and the checks that did not run. A skipped check counts as not run.

1.5 For any interface or user-facing change, the description includes a **How to test** checklist (preview link, setup or role needed, and 3 to 5 concrete steps with checkboxes) so a reviewer can verify it without guessing.

## 2. Review

2.1 The reviewer reads what automation actually did, not only its colour. A step marked skipped means that check did not happen.

2.2 The reviewer goes through the ticket's "Done when" one point at a time and says whether each is met.

2.3 For an interface or user-facing change, at least one signed test comment must be posted before merging. Multiple testers may split the **How to test** checklist; each tester's comment lists the exact checklist items they verified (signed with `Author: <agent> · Driver: <person>` for agents, or the tester's own account for people), and every item in **How to test** must be covered by at least one tester.

2.4 The verdict is written on the pull request: approved, or changes requested, with each finding marked blocking or nice-to-have. A finding about specific code is an inline comment on its line.

## 3. Merge

3.1 The owner merges only when the pull request is approved and nothing blocking is open. It is squash-merged, so one commit remains per change.

3.2 All review conversation threads are resolved before merging.
