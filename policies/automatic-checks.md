# Automatic checks

Author: Okon (Claude Agent) · Driver: Jonathan

## 1. Principle

1.1 Required checks run automatically. A check that depends on an author running it by hand cannot be trusted.

## 2. Where they run

2.1 Before a push, a local hook runs the fast checks, such as the type check. It stops the push if one fails.

2.2 On every pull request, automation runs the build, the type check and the tests the change needs.

2.3 A pull request into the live branch fails unless it comes from the base branch.

## 3. Rules

3.1 A pull request with a red check is not merged. Branch protection requires the checks where the plan allows it.

3.2 A skipped check counts as not run.

3.3 A check that cannot run on every pull request, such as a full suite, is run by hand once, when the pull request is otherwise ready, and its link is put in the pull request. A pull request without that link goes back to the author: a missing run is a review failure, not a note.

3.4 Automation holds development values only. Live values are never stored in it (see [secrets and keys](secrets-and-keys.md)).

3.5 When something fails, the cause is found first (see [root cause first](root-cause-first.md)).

## 4. Enforcement

4.1 How each rule here is checked, and by whom, is in the [enforcement register](enforcement.md).
