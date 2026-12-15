'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { linkedIssueNumbers, validateDescriptionGate, validateEvidenceGate } = require('./review-evidence-gate');

const baseSha = 'a'.repeat(40);
const headSha = 'b'.repeat(40);
const baselineSha = 'c'.repeat(40);
const ticket = {
  number: 123,
  body: `### Success criteria
- C1: The validator reads complete ticket scope.
- C2: The reviewer records evidence for every criterion.`,
};

const pullRequest = {
  body: `## Ticket
Closes #123

## Problem
Review scope was duplicated in pull requests.

## Result
Ticket criteria drive the review evidence record.

## Spec
None: no product specification changed.

## Verification
### Checks run
- Validator tests pass.

### Checks not run
- UI checks: no user-facing behavior changed.

## How to test
- [x] T1: Run the description gate; expected result is a complete linked-ticket scope. Covers: C1 (#123), C2 (#123); Environment: local Node.js; Setup/role: reviewer.
- [x] T2: Run the evidence gate; expected result is a row for each criterion. Covers: C1 (#123); Environment: local Node.js; Setup/role: reviewer.

## Author and driver
Author: Dev Agent · Driver: Project Driver`,
  draft: false,
  user: { login: 'author' },
  base: { sha: baseSha },
  head: { sha: headSha },
};

function sourceVersion(version = `head:${headSha}`) {
  return `[Evidence](https://example.test/evidence); Source: CI run 123; Version: ${version}`;
}

function fixture(overrides = {}) {
  const review = {
    user: { login: 'clad-by-workbench[bot]', type: 'Bot' },
    state: 'APPROVED',
    submitted_at: '2026-12-13T10:00:00Z',
    commit_id: headSha,
    body: `Author: Reviewer Agent · Driver: Project Driver\n\nBase SHA: ${baseSha}
Head SHA: ${headSha}

| Requirement ID | Status | Evidence |
| --- | --- | --- |
| C1 (#123) | Met | ${sourceVersion()} |
| C2 (#123) | Met | ${sourceVersion(`baseline:${baselineSha}`)} |
| T1 | Met | ${sourceVersion()} |
| T2 | Met | ${sourceVersion()} |

Review verdict: approved

<!-- workbench-reviewer: {"role":"Reviewer","agent":"Reviewer Agent","driver":"Project Driver"} -->`,
  };
  const comments = ['T1', 'T2'].map(id => ({
    body: `Tested: ${id}\nHead SHA: ${headSha}\nEnvironment: local Node.js, reviewer role\nAuthor: Reviewer Agent · Driver: Project Driver`,
  }));
  return {
    pullRequest: structuredClone(pullRequest),
    reviews: [review],
    comments,
    unresolvedThreads: 0,
    tickets: [structuredClone(ticket)],
    ...overrides,
  };
}

test('evidence gate requires review attribution before the SHA fields', () => {
  const input = fixture();
  const signature = 'Author: Reviewer Agent · Driver: Project Driver';
  input.reviews[0].body = input.reviews[0].body.replace(signature + '\n\n', '') + '\n\n' + signature;
  assert.ok(validateEvidenceGate(input).some(error => error.includes('must begin with a completed Author/Driver')));
});


test('description gate accepts a complete template and uses ticket criteria as the scope source', () => {
  assert.deepEqual(validateDescriptionGate(fixture()), []);
});

test('description gate rejects a missing required PR section', () => {
  const input = fixture();
  input.pullRequest.body = input.pullRequest.body.replace('## Result\nTicket criteria drive the review evidence record.', '## Result\n');
  assert.ok(validateDescriptionGate(input).some(error => error.includes('Result')));
});

test('description gate rejects an empty required verification subsection', () => {
  const input = fixture();
  input.pullRequest.body = input.pullRequest.body.replace('### Checks not run\n- UI checks: no user-facing behavior changed.', '### Checks not run\n');
  assert.ok(validateDescriptionGate(input).some(error => error.includes('Checks not run')));
});

test('description gate requires explicit non-user-facing statement', () => {
  const input = fixture();
  input.pullRequest.body = input.pullRequest.body.replace(/## How to test[\s\S]*?(?=\n## Author)/, '## How to test\nNone: UI test');
  assert.ok(validateDescriptionGate(input).some(error => error.includes('no user-facing behavior')));
});

test('description gate requires a reason when no specification changed', () => {
  const input = fixture();
  input.pullRequest.body = input.pullRequest.body.replace('None: no product specification changed.', 'None');
  assert.ok(validateDescriptionGate(input).some(error => error.includes('Spec') && error.includes('None:')));
});

test('description gate requires an explicit reason when no ticket applies', () => {
  const input = fixture();
  input.pullRequest.body = input.pullRequest.body.replace('Closes #123', 'No ticket');
  assert.ok(validateDescriptionGate(input).some(error => error.includes('Ticket must link')));
});

test('description gate blocks ticket bodies without C-numbered Success criteria', () => {
  const input = fixture({ tickets: [{ number: 123, body: '### Success criteria\n- All expected work is complete.' }] });
  assert.ok(validateDescriptionGate(input).some(error => error.includes('no readable Success criteria with C IDs')));
});

test('ticket criteria parser accepts bold C IDs used in existing ticket markdown', () => {
  const input = fixture({ tickets: [{ number: 123, body: '### Success criteria\n- **C1 — First outcome is observable.**\n- **C2 — Second outcome is verifiable.**' }] });
  assert.deepEqual(validateDescriptionGate(input), []);
});

test('description gate blocks duplicate criterion identifiers in a linked ticket', () => {
  const input = fixture({ tickets: [{ number: 123, body: '### Success criteria\n- C1: First outcome.\n- C1: Second outcome.' }] });
  assert.ok(validateDescriptionGate(input).some(error => error.includes('duplicate Success criteria IDs')));
});

test('description gate validates T-to-C mappings and permits many-to-many mappings', () => {
  assert.deepEqual(validateDescriptionGate(fixture()), []);
  const input = fixture();
  input.pullRequest.body = input.pullRequest.body.replace('C2 (#123); Environment:', 'C3 (#123); Environment:');
  assert.ok(validateDescriptionGate(input).some(error => error.includes('C3 (#123)')));
});

test('evidence gate requires every ticket C and PR T to have evidence', () => {
  const input = fixture();
  input.reviews[0].body = input.reviews[0].body.replace(`| C2 (#123) | Met | ${sourceVersion(`baseline:${baselineSha}`)} |\n`, '');
  assert.ok(validateEvidenceGate(input).some(error => error.includes('missing an evidence row for C2 (#123)')));
});

test('evidence gate requires each Met row to identify a source and immutable version', () => {
  const input = fixture();
  input.reviews[0].body = input.reviews[0].body.replace(sourceVersion(), '[CI](https://example.test/run/123)');
  assert.ok(validateEvidenceGate(input).some(error => error.includes('identify its source')));
  assert.ok(validateEvidenceGate(input).some(error => error.includes('full source revision')));
});

test('evidence gate rejects current-code evidence tied to a stale PR head', () => {
  const input = fixture();
  input.reviews[0].body = input.reviews[0].body.replace(`Version: head:${headSha}`, `Version: head:${baselineSha}`);
  assert.ok(validateEvidenceGate(input).some(error => error.includes('different from the reviewed PR head')));
});

test('test evidence must be tied to the exact reviewed head', () => {
  const input = fixture();
  input.reviews[0].body = input.reviews[0].body.replace(`| T1 | Met | ${sourceVersion()} |`, `| T1 | Met | ${sourceVersion(`baseline:${baselineSha}`)} |`);
  assert.ok(validateEvidenceGate(input).some(error => error.includes('test evidence must name the current PR head')));
});

test('evidence gate rejects a stale review record and a missing current-head test comment', () => {
  const input = fixture({ comments: [] });
  input.reviews[0].commit_id = baselineSha;
  assert.ok(validateEvidenceGate(input).some(error => error.includes('not for the current PR head')));
  assert.ok(validateEvidenceGate(input).some(error => error.includes('standalone signed test comment')));
});

test('evidence gate blocks unresolved threads, changes requested, and unverified criteria', () => {
  const input = fixture({ unresolvedThreads: 1 });
  input.reviews[0].state = 'CHANGES_REQUESTED';
  input.reviews[0].body = input.reviews[0].body.replace('| C1 (#123) | Met |', '| C1 (#123) | Unverified |');
  assert.ok(validateEvidenceGate(input).some(error => error.includes('remain unresolved')));
  assert.ok(validateEvidenceGate(input).some(error => error.includes('requests changes')));
  assert.ok(validateEvidenceGate(input).some(error => error.includes('C1 (#123) is not marked Met')));
});

test('review submitted under the driver account is rejected', () => {
  const input = fixture();
  input.reviews[0].user = { login: input.pullRequest.user.login, type: 'User' };
  assert.ok(validateEvidenceGate(input).some(error => error.includes('must be submitted by Clad')));
});

test('review requires matching app attribution and native approval', () => {
  const input = fixture();
  input.reviews[0].body = input.reviews[0].body.replace('"agent":"Reviewer Agent"', '"agent":"Other"');
  input.reviews[0].state = 'COMMENTED';
  const errors = validateEvidenceGate(input);
  assert.ok(errors.some(error => error.includes('attribution must identify')));
  assert.ok(errors.some(error => error.includes('GitHub state APPROVED')));
});

test('draft PRs do not need reviewer evidence yet', () => {
  const input = fixture({ reviews: [], comments: [] });
  input.pullRequest.draft = true;
  assert.deepEqual(validateEvidenceGate(input), []);
});

test('runtime loads linked tickets from the current Ticket heading', () => {
  assert.deepEqual(linkedIssueNumbers(pullRequest.body), ['123']);
  assert.deepEqual(linkedIssueNumbers('## Ticket\nCloses #12 and #34, #12\n\n## Problem\nSee #56'), ['12', '34']);
});
