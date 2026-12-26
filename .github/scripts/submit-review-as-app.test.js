'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const { appJwt, attribution, validateReviewSignature, getRepositoryScopedToken, submitReview } = require('./submit-review-as-app');

test('App JWT is signed and uses GitHub App issuer', () => {
  const { privateKey, publicKey } = crypto.generateKeyPairSync('rsa', { modulusLength: 2048 });
  const token = appJwt('1234', privateKey.export({ type: 'pkcs8', format: 'pem' }), 1000);
  const [header, payload, signature] = token.split('.');
  assert.equal(JSON.parse(Buffer.from(header, 'base64url')).alg, 'RS256');
  assert.equal(JSON.parse(Buffer.from(payload, 'base64url')).iss, '1234');
  assert.equal(crypto.verify('RSA-SHA256', Buffer.from(`${header}.${payload}`), publicKey, Buffer.from(signature, 'base64url')), true);
});

test('review attribution is machine-readable and requires role, agent, and driver', () => {
  assert.match(attribution('Reviewer', 'Boma', 'Jonathan'), /"role":"Reviewer".*"agent":"Boma".*"driver":"Jonathan"/);
  assert.throws(() => attribution('Reviewer', '', 'Jonathan'), /agent attribution/);
});

test('review submission refuses a changed PR head before posting a review', async () => {
  const originalFetch = global.fetch;
  const { privateKey } = crypto.generateKeyPairSync('rsa', { modulusLength: 2048 });
  const pem = privateKey.export({ type: 'pkcs8', format: 'pem' });
  const calls = [];
  global.fetch = async (url, options) => {
    calls.push({ url, options });
    if (url.endsWith('/access_tokens')) return { ok: true, json: async () => ({ token: 'installation-token' }) };
    if (url.includes('/installation/repositories')) return { ok: true, json: async () => ({ total_count: 1, repositories: [{ full_name: 'owner/repo' }] }) };
    if (url.endsWith('/pulls/7')) return { ok: true, json: async () => ({ head: { sha: 'new-head' } }) };
    throw new Error('Review must not be submitted');
  };
  try {
    await assert.rejects(submitReview({
      appId: '123', installationId: '456', privateKey: pem, owner: 'owner', repo: 'repo',
      number: 7, expectedHead: 'old-head', event: 'REQUEST_CHANGES', body: 'Author: Boma (Antigravity Agent) · Driver: Jonathan\n\nFix this\n\nReview verdict: changes requested',
      role: 'Reviewer', agent: 'Boma', driver: 'Jonathan',
    }), /Pull request head changed/);
    assert.equal(calls.length, 3);
    assert.deepEqual(JSON.parse(calls[0].options.body), { repositories: ['repo'], permissions: { pull_requests: 'write' } });
  } finally { global.fetch = originalFetch; }
});

test('visible signature matches the reviewer and driver', () => {
  assert.doesNotThrow(() => validateReviewSignature('Author: Boma (Antigravity Agent) · Driver: Jonathan\n\nReview text', 'Boma', 'Jonathan'));
  assert.doesNotThrow(() => validateReviewSignature('Author: Boma · Driver: Jonathan', 'Boma', 'Jonathan'));
  for (const body of [
    '',
    'Review text without a signature',
    'Author: Other · Driver: Jonathan',
    'Author: Boma · Driver: Other',
    'Author: Boma',
    '<!-- Author: Boma · Driver: Jonathan -->',
    '\x60\x60\x60\nAuthor: Boma · Driver: Jonathan\n\x60\x60\x60',
    'More text\n\nAuthor: Boma · Driver: Jonathan',
    '\x60\x60\x60\nexample\n\x60\x60\x60\nAuthor: Boma · Driver: Jonathan',
    'Author: Boma · Driver: Jonathan\nAuthor: Boma · Driver: Jonathan',
    'Author: Boma · Driver: Jonathan\n<!-- workbench-reviewer: {} -->',
  ]) assert.throws(() => validateReviewSignature(body, 'Boma', 'Jonathan'));
  assert.throws(() => attribution('Reviewer', 'Boma\nOther', 'Jonathan'));
  assert.throws(() => attribution('Reviewer', 'Boma', 'Jonathan\nOther'));
});

test('missing or mismatched signatures fail before any GitHub request', async () => {
  const originalFetch = global.fetch;
  let calls = 0;
  global.fetch = async () => { calls += 1; throw new Error('Unexpected request'); };
  try {
    for (const body of ['Unsigned review', 'Author: Other · Driver: Jonathan', 'Author: Boma · Driver: Other']) {
      await assert.rejects(submitReview({
        appId: '123', installationId: '456', privateKey: 'invalid-key',
        owner: 'owner', repo: 'repo', number: 7, expectedHead: 'head',
        event: 'APPROVE', body, role: 'Reviewer', agent: 'Boma', driver: 'Jonathan',
      }), /signature|Author and Driver/);
    }
    assert.equal(calls, 0);
  } finally { global.fetch = originalFetch; }
});

test('submits the visible signature with matching machine-readable attribution', async () => {
  const originalFetch = global.fetch;
  const { privateKey } = crypto.generateKeyPairSync('rsa', { modulusLength: 2048 });
  const calls = [];
  global.fetch = async (url, options) => {
    calls.push({ url, options });
    if (url.endsWith('/access_tokens')) return { ok: true, json: async () => ({ token: 'installation-token' }) };
    if (url.includes('/installation/repositories')) return { ok: true, json: async () => ({ total_count: 1, repositories: [{ full_name: 'owner/repo' }] }) };
    if (url.endsWith('/pulls/7')) return { ok: true, json: async () => ({ head: { sha: 'head' } }) };
    if (url.endsWith('/pulls/7/reviews')) return { ok: true, json: async () => ({ state: 'APPROVED' }) };
    throw new Error('Unexpected request');
  };
  try {
    const result = await submitReview({
      appId: '123', installationId: '456', privateKey,
      owner: 'owner', repo: 'repo', number: 7, expectedHead: 'head', event: 'APPROVE',
      body: 'Author: Boma (Antigravity Agent) · Driver: Jonathan\n\nReview complete.\n\nReview verdict: approved',
      comments: [{ path: 'src/example.js', line: 12, side: 'RIGHT', body: 'Author: Boma · Driver: Jonathan\n\nCheck this path.' }],
      role: 'Reviewer', agent: 'Boma', driver: 'Jonathan',
    });
    assert.equal(result.state, 'APPROVED');
    assert.equal(calls.length, 4);
    const payload = JSON.parse(calls[3].options.body);
    assert.equal(payload.commit_id, 'head');
    assert.equal(payload.comments[0].path, 'src/example.js');
    assert.equal(payload.comments[0].line, 12);
    assert.ok(payload.body.startsWith('Author: Boma (Antigravity Agent) · Driver: Jonathan\n\nReview complete.'));
    assert.ok(payload.body.endsWith(attribution('Reviewer', 'Boma', 'Jonathan')));
  } finally { global.fetch = originalFetch; }
});

test('verdict and native event must agree before contacting GitHub', async () => {
  const originalFetch = global.fetch;
  let calls = 0;
  global.fetch = async () => { calls++; throw new Error('Unexpected request'); };
  try {
    for (const [event, verdict] of [['APPROVE', 'changes requested'], ['REQUEST_CHANGES', 'approved'], ['COMMENT', 'changes requested'], ['APPROVE', '']]) {
      await assert.rejects(submitReview({
        appId: '123', installationId: '456', privateKey: 'invalid-key', owner: 'owner', repo: 'repo',
        number: 7, expectedHead: 'head', event, body: 'Author: Boma · Driver: Jonathan\n\nReview verdict: ' + verdict,
        role: 'Reviewer', agent: 'Boma', driver: 'Jonathan',
      }), /verdict/);
    }
    assert.equal(calls, 0);
  } finally { global.fetch = originalFetch; }
});

test('inline comments require a valid location and matching authorship before GitHub access', async () => {
  const originalFetch = global.fetch;
  let calls = 0;
  global.fetch = async () => { calls++; throw new Error('Unexpected request'); };
  try {
    for (const comment of [
      { path: '../secret', line: 1, side: 'RIGHT', body: 'Author: Boma · Driver: Jonathan' },
      { path: 'src/file.js', line: 0, side: 'RIGHT', body: 'Author: Boma · Driver: Jonathan' },
      { path: 'src/file.js', line: 1, side: 'RIGHT', body: 'Author: Other · Driver: Jonathan' },
    ]) {
      await assert.rejects(submitReview({
        appId: '123', installationId: '456', privateKey: 'invalid-key', owner: 'owner', repo: 'repo',
        number: 7, expectedHead: 'head', event: 'APPROVE',
        body: 'Author: Boma · Driver: Jonathan\n\nReview verdict: approved',
        role: 'Reviewer', agent: 'Boma', driver: 'Jonathan', comments: [comment],
      }), /comment|signature|attribution/i);
    }
    assert.equal(calls, 0);
  } finally { global.fetch = originalFetch; }
});

test('repository-scoped installation token can publish without the app key', async () => {
  const originalFetch = global.fetch;
  const calls = [];
  global.fetch = async (url, options) => {
    calls.push(url);
    if (url.includes('/installation/repositories')) return { ok: true, json: async () => ({ total_count: 1, repositories: [{ full_name: 'owner/repo' }] }) };
    if (url.endsWith('/pulls/7')) return { ok: true, json: async () => ({ head: { sha: 'head' } }) };
    if (url.endsWith('/pulls/7/reviews')) return { ok: true, json: async () => ({ state: 'APPROVED' }) };
    throw new Error('Unexpected request');
  };
  try {
    const result = await submitReview({
      installationToken: 'scoped-token', owner: 'owner', repo: 'repo', number: 7, expectedHead: 'head',
      event: 'APPROVE', body: 'Author: Boma · Driver: Jonathan\n\nReview verdict: approved',
      role: 'Reviewer', agent: 'Boma', driver: 'Jonathan',
    });
    assert.equal(result.state, 'APPROVED');
    assert.equal(calls.length, 3);
    assert.ok(calls[0].includes('/installation/repositories'));
  } finally { global.fetch = originalFetch; }
});

test('rejects a token with access to another repository before submitting', async () => {
  const originalFetch = global.fetch;
  let calls = 0;
  global.fetch = async () => {
    calls++;
    return { ok: true, json: async () => ({ total_count: 2, repositories: [{ full_name: 'owner/repo' }] }) };
  };
  try {
    await assert.rejects(submitReview({
      installationToken: 'broad-token', owner: 'owner', repo: 'repo', number: 7, expectedHead: 'head',
      event: 'APPROVE', body: 'Author: Boma · Driver: Jonathan\n\nReview verdict: approved',
      role: 'Reviewer', agent: 'Boma', driver: 'Jonathan',
    }), /scoped to the target repository/);
    assert.equal(calls, 1);
  } finally { global.fetch = originalFetch; }
});

test('refreshes an expired token and validates the replacement repository scope', async () => {
  const originalFetch = global.fetch;
  const { privateKey } = crypto.generateKeyPairSync('rsa', { modulusLength: 2048 });
  const refreshedToken = 'fresh-secret-token';
  const calls = [];
  global.fetch = async (url, options) => {
    calls.push({ url, options });
    if (url.includes('/installation/repositories')) {
      if (options.headers.authorization === 'Bearer stale-secret-token') {
        return { ok: false, status: 401, json: async () => ({ message: 'expired stale-secret-token' }) };
      }
      return { ok: true, status: 200, json: async () => ({ total_count: 1, repositories: [{ full_name: 'owner/repo' }] }) };
    }
    if (url.endsWith('/access_tokens')) {
      return { ok: true, status: 201, json: async () => ({ token: refreshedToken }) };
    }
    throw new Error('Unexpected request');
  };
  try {
    const token = await getRepositoryScopedToken({
      installationToken: 'stale-secret-token', appId: '123', installationId: '456',
      privateKey, owner: 'owner', repo: 'repo',
    });
    assert.equal(token, refreshedToken);
    assert.equal(calls.length, 3);
    assert.deepEqual(JSON.parse(calls[1].options.body), {
      repositories: ['repo'], permissions: { pull_requests: 'write' },
    });
  } finally { global.fetch = originalFetch; }
});

test('HTTP 422 names the target repository and install action without exposing token data', async () => {
  const originalFetch = global.fetch;
  const { privateKey } = crypto.generateKeyPairSync('rsa', { modulusLength: 2048 });
  global.fetch = async () => ({
    ok: false, status: 422,
    json: async () => ({ message: 'secret-token-from-api should not escape' }),
  });
  try {
    await assert.rejects(getRepositoryScopedToken({
      appId: '123', installationId: '456', privateKey, owner: 'owner', repo: 'private-repo',
    }), error => {
      assert.match(error.message, /owner\/private-repo/);
      assert.match(error.message, /Install Clad by Workbench/);
      assert.match(error.message, /enable this repository/);
      assert.doesNotMatch(error.message, /secret-token-from-api/);
      assert.doesNotMatch(error.message, /Bearer\s|installation-token/);
      return true;
    });
  } finally { global.fetch = originalFetch; }
});

test('expired token without app credentials fails safely without echoing the token', async () => {
  const originalFetch = global.fetch;
  global.fetch = async () => ({
    ok: false, status: 401,
    json: async () => ({ message: 'rejected private-value-123' }),
  });
  try {
    await assert.rejects(getRepositoryScopedToken({
      installationToken: 'private-value-123', owner: 'owner', repo: 'repo',
    }), error => {
      assert.match(error.message, /expired or invalid/);
      assert.doesNotMatch(error.message, /private-value-123/);
      return true;
    });
  } finally { global.fetch = originalFetch; }
});
