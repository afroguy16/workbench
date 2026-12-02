# Testing

Author: Okon (Claude Agent) · Driver: Jonathan

## 1. Start from the contract

1.1 For every behaviour change, find the spec and its acceptance points.

1.2 Write a test for the allowed behaviour and one for the rejected behaviour.

1.3 For a limit, test the value at the limit and the first value beyond it.

1.4 For a save, check the result and that nothing else changed.

1.5 Name each test after the step of the spec it covers.

## 2. Levels

2.1 End-to-end tests drive the product in a real browser and are the main safety net, one file per flow.

2.2 The type check always runs first.

2.3 Database rules are tested against a local test database as a fake user, inside a transaction that is rolled back.

## 3. Test data and safety

3.1 Every end-to-end run uses a local database built from the checked-in schema and thrown away afterwards. A test refuses to start unless the database address is local.

3.2 The admin key of a throwaway database is never used with a hosted project, and no key of a live or development project is given to a test.

3.3 Fake accounts use obviously fake data. No test uses a real person's number, name or photo.

3.4 Each test creates its own data, does not depend on earlier runs or order, and removes what it created.

3.5 Only the tests of sign-up create an account through the sign-up screen. Every other test reuses a saved logged-in session.

3.6 A test that reaches a hosted project has the wrong configuration. It is fixed, and a hosted limit is never raised to make a suite pass.

## 4. When a test fails

4.1 Read the failure and its screenshot first. Fix the product if it is wrong. Fix the test only if the contract changed.

4.2 A changed screenshot is a question, not a failure: confirm the change was intended, then update the saved image in the same pull request and say so.

4.3 When a correct test fails because the product lacks something the spec promises, and a ticket exists, mark the test as an expected failure with a reason that names the ticket. The pull request that fixes the gap removes the mark.

4.4 A correct test is never rewritten, deleted or loosened to get around a gap. If no ticket exists, stop and report it so one is created.

4.5 A test is changed only when the test itself is the cause, such as a wrong selector or a timing problem.

4.6 The final report of a testing pull request lists every expected failure and why the cause is the missing feature and not the test.

4.7 The wider rule is [root cause first](root-cause-first.md).

## 5. Enforcement

5.1 How each rule here is checked, and by whom, is in the [enforcement register](enforcement.md).
