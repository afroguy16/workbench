'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const { appJwt, attribution, submitReview } = require('./submit-review-as-app');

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
    if (url.endsWith('/pulls/7')) return { ok: true, json: async () => ({ head: { sha: 'new-head' } }) };
    throw new Error('Review must not be submitted');
  };
  try {
    await assert.rejects(submitReview({
      appId: '123', installationId: '456', privateKey: pem, owner: 'owner', repo: 'repo',
      number: 7, expectedHead: 'old-head', event: 'REQUEST_CHANGES', body: 'Fix this',
      role: 'Reviewer', agent: 'Boma', driver: 'Jonathan',
    }), /Pull request head changed/);
    assert.equal(calls.length, 2);
    assert.deepEqual(JSON.parse(calls[0].options.body), { repositories: ['repo'], permissions: { pull_requests: 'write' } });
  } finally { global.fetch = originalFetch; }
});
