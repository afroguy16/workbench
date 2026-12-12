# Pull requests and review

Author: Okon (Claude Agent) · Driver: Jonathan
Updated 2 Dec by Ovie (Antigravity Agent) · Driver: Jonathan: added rule 3.2 requiring all review threads to be resolved before merge.
Updated 3 Dec by Ovie (Antigravity Agent) · Driver: Jonathan: added rule 1.5 requiring a How to test checklist on user-facing pull requests.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require completed pull requests to move to ready and notify the reviewer.

## 1. Pull requests

1.1 Nobody pushes to or works on the base or live branch. Every change reaches it through a pull request, opened as a draft after the first commit.

1.2 Specific files are staged, never everything at once. Credentials, local environment files, local databases and generated files stay out of every commit (see [secrets and keys](secrets-and-keys.md)).

1.3 The description names the ticket, says the problem and the result, names the spec that changed, and carries the author and driver lines. Every section of the template is completed or marked none.

1.4 The author lists the checks that ran and the checks that did not run. A skipped check counts as not run.

1.5 For any interface or user-facing change, the description includes a **How to test** checklist with item IDs (`T1`, `T2`, `T3`…), preview link, and setup or role needed so a tester can verify it without guessing.

### 1.6 Ready for review

When implementation and its required checks are complete, the author marks the pull request ready for review and notifies the assigned reviewer. If a failed check can be fixed by the author, the author keeps working instead of requesting review. Report a genuine blocker promptly.

## 2. Review

2.1 The reviewer reads what automation actually did, not only its colour. A step marked skipped means that check did not happen.

2.2 The reviewer goes through the ticket's "Done when" one point at a time and says whether each is met.

2.3 For an interface or user-facing change, the reviewer owns seeing that testing happens and runs **How to test** by default without waiting for a separate tester. Other testers may also verify all or part of the checklist. Each tester posts a **standalone** signed test comment (separate from review/verdict text) listing the exact item IDs they verified (for example `Tested: T1, T2`), and every item (`T1`…`Tn`) must be covered by at least one signed test comment and ticked (`[x]`) in **How to test** before merging.

2.4 The verdict is written on the pull request: approved, or changes requested, with each finding marked blocking or nice-to-have. A finding about specific code is an inline comment on its line.

## 3. Merge

3.1 The owner merges only when the pull request is approved and nothing blocking is open. It is squash-merged, so one commit remains per change.

3.2 All review conversation threads are resolved before merging.
