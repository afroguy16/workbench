# Pull requests and review

Author: Okon (Claude Agent) · Driver: Jonathan

## 1. Branches and commits

1.1 Work branches from an up-to-date base branch. Nobody pushes directly to the base or live branch, and nobody works on them directly.

1.2 Branch names are <type>/<scope>-<short-description>, for example fix/login-timeout. A generic name that can carry the next change may be renamed once the work is known.

1.3 Commit subjects are type(scope): description, for example docs(policies): add intake check. Types are feat, fix, docs, test, ui and chore.

1.4 Specific files are staged. Staging everything at once is not done. Credentials, local environment files, local databases and generated files stay out of every commit (see [secrets and keys](secrets-and-keys.md)).

## 2. Pull requests

2.1 Every change reaches the base branch through a pull request. A pull request is opened as a draft after the first commit.

2.2 The description completes every section of the template or marks it none. It names the ticket and says the problem, the result, the spec that changed and the checks that ran. It carries the author and driver lines.

2.3 A visual change includes a screenshot in each theme.

2.4 A change is ready when it has one purpose, matches the spec, updates the spec, includes its tests, passes the [automatic checks](automatic-checks.md) and states any limit a reviewer should know.

## 3. Review

3.1 Every pull request is reviewed before the owner merges it.

3.2 The author lists the checks that ran and the checks that did not run. A skipped check counts as not run.

3.3 The reviewer reads what automation actually did, not only its colour. A step marked skipped means that check did not happen.

3.4 The reviewer goes through the ticket's "Done when" one point at a time and says whether each is met.

3.5 For an interface change, the reviewer opens the preview and runs the changed flow.

3.6 The verdict is written on the pull request: approved, or changes requested, with each finding marked blocking or nice-to-have. A finding about specific code is an inline comment on its line. The summary carries the verdict and a "Done when" table.

## 4. Merge

4.1 The owner merges only when the pull request is approved and nothing blocking is open.

4.2 The pull request is squash-merged, so one clean commit remains per change. The merged branch is deleted by the platform.

## 5. Enforcement

5.1 How each rule here is checked, and by whom, is in the [enforcement register](enforcement.md).
