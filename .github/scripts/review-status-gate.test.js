'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { activeChangeRequests } = require('./review-status-gate');

const review=(login,state,submitted_at,commit_id='head')=>({user:{login},state,submitted_at,commit_id});

test('passes with no change request',()=>assert.equal(activeChangeRequests([review('r','APPROVED','2026-01-01')],'head').length,0));
test('fails while any reviewer has an active change request',()=>assert.equal(activeChangeRequests([review('a','CHANGES_REQUESTED','2026-01-01'),review('b','COMMENTED','2026-01-02')],'head').length,1));
test('later approval from same reviewer on current head clears request',()=>assert.equal(activeChangeRequests([review('a','CHANGES_REQUESTED','2026-01-01'),review('a','APPROVED','2026-01-02','head')],'head').length,0));
test('approval from another reviewer does not clear request',()=>assert.equal(activeChangeRequests([review('a','CHANGES_REQUESTED','2026-01-01'),review('b','APPROVED','2026-01-02','head')],'head').length,1));
test('approval on an old head does not clear request',()=>assert.equal(activeChangeRequests([review('a','CHANGES_REQUESTED','2026-01-01'),review('a','APPROVED','2026-01-02','old')],'head').length,1));
test('dismissed request is ignored',()=>assert.equal(activeChangeRequests([review('a','DISMISSED','2026-01-01')],'head').length,0));
test('later comment does not clear request',()=>assert.equal(activeChangeRequests([review('a','CHANGES_REQUESTED','2026-01-01'),review('a','COMMENTED','2026-01-02','head')],'head').length,1));

test('Clad approval must match the current head after a push', () => {
  const { reviewStatus } = require('./review-status-gate');
  const clad = { ...review('clad-by-workbench[bot]', 'APPROVED', '2026-01-01', 'A'), user: { login: 'clad-by-workbench[bot]', type: 'Bot' } };
  assert.equal(reviewStatus([clad], 'A').passed, true);
  assert.equal(reviewStatus([clad], 'B').passed, false);
  assert.equal(reviewStatus([clad, { ...clad, commit_id: 'B', submitted_at: '2026-01-02' }], 'B').passed, true);
});

test('status rejects non-Clad, dismissed, and superseded approvals', () => {
  const { reviewStatus } = require('./review-status-gate');
  const clad = { ...review('clad-by-workbench[bot]', 'APPROVED', '2026-01-01', 'B'), user: { login: 'clad-by-workbench[bot]', type: 'Bot' } };
  assert.equal(reviewStatus([{ ...clad, user: { login: 'clad-by-workbench[bot]', type: 'User' } }], 'B').passed, false);
  assert.equal(reviewStatus([{ ...clad, state: 'DISMISSED' }], 'B').passed, false);
  assert.equal(reviewStatus([clad, { ...clad, state: 'CHANGES_REQUESTED', submitted_at: '2026-01-02' }], 'B').passed, false);
});
