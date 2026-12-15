'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { validateDescriptionGate, validateEvidenceGate } = require('./review-evidence-gate');

const pullRequest = {
  body: `## Ticket(s)
Closes #123

## Problem
The acceptance evidence was hard to audit.

## Result
The review record is checked.

## Acceptance criteria
- C1 (#123): Every listed criterion has a review evidence row.

## Spec changed
The review policy and skill.

## Checks run
- Validator tests pass.

## Checks not run
- UI tests: no interface changed.

## How to test
- [x] T1: Open the preview; Environment: https://example.test/preview; Setup/role: reviewer.

Author: Dev Agent · Driver: Project Driver`,
  draft: false,
  user: { login: 'author' },
  base: { sha: 'base-sha' },
  head: { sha: 'head-sha' },
};

function fixture(overrides = {}) {
  const review = {
    user: { login: 'clad-by-workbench[bot]', type: 'Bot' },
    state: 'APPROVED',
    submitted_at: '2026-12-13T10:00:00Z',
    commit_id: 'head-sha',
    body: `Author: Reviewer Agent · Driver: Project Driver\n\nBase SHA: base-sha
Head SHA: head-sha

| Requirement ID | Status | Evidence |
| --- | --- | --- |
| C1 | Met | [Run 123](https://example.test/run/123) |
| T1 | Met | [Preview evidence](https://example.test/preview) |

Review verdict: approved

<!-- workbench-reviewer: {"role":"Reviewer","agent":"Reviewer Agent","driver":"Project Driver"} -->`,
  };
  const comment = {
    body: `Tested: T1
Head SHA: head-sha
Environment: https://example.test/preview, reviewer role
Author: Reviewer Agent · Driver: Project Driver`,
  };
  return {
    pullRequest: structuredClone(pullRequest),
    reviews: [review],
    comments: [comment],
    unresolvedThreads: 0,
    tickets: [{ number: 123, body: `## Done when\n- Every listed criterion has a review evidence row.` }],
    ...overrides,
  };
}

test('description gate passes a complete template with exact ticket criteria before review', () => {
  const input = fixture({ reviews: [], comments: [] });
  input.pullRequest.draft = false;
  assert.deepEqual(validateDescriptionGate(input), []);
});

test('a ready PR can pass the description gate while the review gate waits for evidence', () => {
  const input = fixture({ reviews: [], comments: [] });
  input.pullRequest.draft = false;
  assert.deepEqual(validateDescriptionGate(input), []);
  assert.ok(validateEvidenceGate(input).some(error => error.includes('must submit the structured review record')));
});

test('description gate blocks when a ticket Done when point is omitted', () => {
  const input = fixture({
    tickets: [{ number: 123, body: `## Done when\n- Every listed criterion has a review evidence row.\n- Stale review heads block the check.` }],
  });
  assert.ok(validateDescriptionGate(input).some(error => error.includes('list 1 of 2 Done when points')));
});

test('description gate blocks a missing required section', () => {
  const input = fixture();
  input.pullRequest.body = input.pullRequest.body.replace('## Result\nThe review record is checked.', '## Result\n');
  assert.ok(validateDescriptionGate(input).some(error => error.includes('Result')));
});

test('passes when the current PR, review record, test comment, and threads are complete', () => {
  assert.deepEqual(validateEvidenceGate(fixture()), []);
});

test('a shared driver account cannot submit an official review', () => {
  const input = fixture();
  input.reviews[0].user = { login: input.pullRequest.user.login, type: 'User' };
  assert.ok(validateEvidenceGate(input).some(error => error.includes('must be submitted by Clad')));
});

test('blocks a missing PR section', () => {
  const input = fixture();
  input.pullRequest.body = input.pullRequest.body.replace('## Checks run\n- Validator tests pass.', '## Checks run\n');
  assert.ok(validateEvidenceGate(input).some(error => error.includes('Checks run')));
});

test('blocks a stale review head', () => {
  const input = fixture();
  input.reviews[0].commit_id = 'old-head';
  assert.ok(validateEvidenceGate(input).some(error => error.includes('current PR head')));
});

test('blocks a missing acceptance criterion evidence row', () => {
  const input = fixture();
  input.reviews[0].body = input.reviews[0].body.replace('| C1 | Met | [Run 123](https://example.test/run/123) |\n', '');
  assert.ok(validateEvidenceGate(input).some(error => error.includes('missing an evidence row for C1')));
});

test('blocks a ticket criterion omitted from the PR description', () => {
  const input = fixture({
    tickets: [{ number: 123, body: `## Done when\n- Every listed criterion has a review evidence row.\n- Stale review heads block the check.` }],
  });
  assert.ok(validateEvidenceGate(input).some(error => error.includes('list 1 of 2 Done when points')));
});

test('blocks a rewritten ticket criterion that does not match the ticket', () => {
  const input = fixture();
  input.pullRequest.body = input.pullRequest.body.replace('Every listed criterion has a review evidence row.', 'Every criterion is reviewed.');
  assert.ok(validateEvidenceGate(input).some(error => error.includes('do not reproduce every Done when point')));
});

test('blocks an unverified criterion', () => {
  const input = fixture();
  input.reviews[0].body = input.reviews[0].body.replace('| C1 | Met |', '| C1 | Unverified |');
  assert.ok(validateEvidenceGate(input).some(error => error.includes('C1 is not marked Met')));
});

test('blocks a missing signed test comment for the current head', () => {
  const input = fixture({ comments: [] });
  assert.ok(validateEvidenceGate(input).some(error => error.includes('standalone signed test comment')));
});

test('blocks unresolved review threads', () => {
  const input = fixture({ unresolvedThreads: 1 });
  assert.ok(validateEvidenceGate(input).some(error => error.includes('remain unresolved')));
});

test('blocks a changes-requested verdict', () => {
  const input = fixture();
  input.reviews[0].state = 'CHANGES_REQUESTED';
  input.reviews[0].body = input.reviews[0].body.replace('Review verdict: approved', 'Review verdict: changes requested');
  assert.ok(validateEvidenceGate(input).some(error => error.includes('requests changes')));
});

test('permits a valid draft without a reviewer record', () => {
  const input = fixture({ reviews: [], comments: [] });
  input.pullRequest.draft = true;
  input.pullRequest.body = input.pullRequest.body.replace('[x] T1', '[ ] T1');
  assert.deepEqual(validateEvidenceGate(input), []);
});

test('selects the new format only for the singular Ticket heading', () => {
  const { usesSuccessCriteriaFormat } = require('./review-evidence-gate');
  assert.equal(usesSuccessCriteriaFormat('## Ticket\nCloses #63'), true);
  assert.equal(usesSuccessCriteriaFormat('## Ticket(s)\nCloses #67'), false);
  assert.equal(usesSuccessCriteriaFormat('## Problem\nA ticket is missing'), false);
});

// Exercise the new format in the same trusted test job during the transition.
require('./review-scope-gate.test.js');

test('Clad approval on an earlier head cannot satisfy the evidence gate', () => {
  const input = fixture();
  input.reviews[0].commit_id = 'previous-head';
  assert.ok(validateEvidenceGate(input).some(error => error.includes('not for the current PR head')));
});
