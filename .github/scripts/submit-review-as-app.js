'use strict';

const crypto = require('node:crypto');

function appJwt(appId, privateKey, now = Math.floor(Date.now() / 1000)) {
  const b64 = value => Buffer.from(JSON.stringify(value)).toString('base64url');
  const unsigned = b64({ alg: 'RS256', typ: 'JWT' }) + '.' + b64({ iat: now - 60, exp: now + 540, iss: appId });
  const signer = crypto.createSign('RSA-SHA256');
  signer.update(unsigned);
  return unsigned + '.' + signer.sign(privateKey, 'base64url');
}

function attribution(role, agent, driver) {
  for (const [label, value] of Object.entries({ role, agent, driver })) {
    if (!value || typeof value !== 'string' || value.trim() !== value) throw new Error(`Missing or invalid ${label} attribution.`);
  }
  return `<!-- workbench-reviewer: ${JSON.stringify({ role, agent, driver })} -->`;
}

async function request(url, token, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: {
      authorization: `Bearer ${token}`,
      accept: 'application/vnd.github+json',
      'content-type': 'application/json',
      'x-github-api-version': '2022-11-28',
      ...options.headers,
    },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(`GitHub API request failed: ${response.status} ${data.message || ''}`);
  return data;
}

async function submitReview({ appId, installationId, privateKey, owner, repo, number, expectedHead, event, body, role, agent, driver }) {
  if (!['APPROVE', 'REQUEST_CHANGES', 'COMMENT'].includes(event)) throw new Error('Review event must be APPROVE, REQUEST_CHANGES, or COMMENT.');
  const jwt = appJwt(appId, privateKey);
  const installation = await request(`https://api.github.com/app/installations/${installationId}/access_tokens`, jwt, { method: 'POST', body: JSON.stringify({ repositories: [repo], permissions: { pull_requests: 'write' } }) });
  const token = installation.token;
  const pr = await request(`https://api.github.com/repos/${owner}/${repo}/pulls/${number}`, token);
  if (pr.head.sha !== expectedHead) throw new Error(`Pull request head changed: expected ${expectedHead}, found ${pr.head.sha}.`);
  const metadata = attribution(role, agent, driver);
  return request(`https://api.github.com/repos/${owner}/${repo}/pulls/${number}/reviews`, token, {
    method: 'POST',
    body: JSON.stringify({ commit_id: expectedHead, event, body: `${body.trim()}\n\n${metadata}` }),
  });
}

async function main() {
  const result = await submitReview({
    appId: process.env.REVIEWER_APP_ID,
    installationId: process.env.REVIEWER_INSTALLATION_ID,
    privateKey: process.env.REVIEWER_APP_PRIVATE_KEY?.replace(/\\n/g, '\n'),
    owner: process.env.REPOSITORY_OWNER,
    repo: process.env.REPOSITORY_NAME,
    number: Number(process.env.PR_NUMBER),
    expectedHead: process.env.EXPECTED_HEAD_SHA,
    event: process.env.REVIEW_EVENT,
    body: process.env.REVIEW_BODY || '',
    role: process.env.REVIEWER_ROLE,
    agent: process.env.REVIEWER_AGENT,
    driver: process.env.REVIEW_DRIVER,
  });
  console.log(`Review ${result.id} submitted at ${result.commit_id} as ${result.state}.`);
}

if (require.main === module) main().catch(error => { console.error(error.message); process.exitCode = 1; });
module.exports = { appJwt, attribution, submitReview };
