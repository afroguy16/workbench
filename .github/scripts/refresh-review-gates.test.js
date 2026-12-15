'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { pullRequestNumber, selectRun, refreshGates } = require('./refresh-review-gates');

const head = 'a'.repeat(40);
const run = (id, overrides = {}) => ({
  id, event: 'pull_request', head_sha: head, status: 'completed',
  pull_requests: [{ number: 7 }], ...overrides,
});

test('accepts review and PR comment numbers', () => {
  assert.equal(pullRequestNumber({ pull_request: { number: 7 } }), 7);
  assert.equal(pullRequestNumber({ issue: { number: 7 } }), 7);
  assert.throws(() => pullRequestNumber({}), /number/);
});

test('selects only the latest original run for this PR and head', () => {
  assert.equal(selectRun([
    run(1), run(2), run(3, { event: 'pull_request_review' }),
    run(4, { head_sha: 'b'.repeat(40) }), run(5, { pull_requests: [{ number: 8 }] }),
  ], 7, head).id, 2);
});

test('reruns both original workflows after in-progress runs finish', async () => {
  const calls = [];
  let checks = 0;
  let pauses = 0;
  const request = async (path, options) => {
    calls.push([path, options?.method]);
    if (path === '/pulls/7') return { state: 'open', head: { sha: head } };
    if (path.includes('/runs?')) {
      const id = path.includes('evidence') ? 10 : 20;
      return { workflow_runs: [run(id, { status: ++checks === 1 ? 'in_progress' : 'completed' })] };
    }
    if (options?.method === 'POST') return null;
    throw new Error('Unexpected request');
  };
  await refreshGates({ number: 7, request, pause: async () => { pauses++; }, attempts: 3 });
  assert.equal(pauses, 1);
  assert.deepEqual(calls.filter(([, method]) => method === 'POST').map(([path]) => path),
    ['/actions/runs/10/rerun', '/actions/runs/20/rerun']);
});

test('does not refresh a closed PR or a head that changes mid-refresh', async () => {
  let calls = 0;
  const closed = await refreshGates({ number: 7, request: async () => {
    calls++; return { state: 'closed' };
  } });
  assert.match(closed, /closed/);
  assert.equal(calls, 1);
  calls = 0;
  const changed = await refreshGates({ number: 7, request: async () => ({
    state: 'open', head: { sha: ++calls === 1 ? head : 'b'.repeat(40) },
  }) });
  assert.match(changed, /changed/);
});

test('reports missing runs and API failures', async () => {
  const request = async path => path === '/pulls/7'
    ? { state: 'open', head: { sha: head } } : { workflow_runs: [] };
  await assert.rejects(refreshGates({ number: 7, request, pause: async () => {}, attempts: 2 }), /No completed/);
  await assert.rejects(refreshGates({ number: 7, request: async (path, options) => {
    if (options?.method === 'POST') throw new Error('403');
    return path === '/pulls/7' ? { state: 'open', head: { sha: head } } : { workflow_runs: [run(10)] };
  } }), /403/);
});
