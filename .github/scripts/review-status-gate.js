'use strict';

const fs = require('node:fs');

function activeChangeRequests(reviews, headSha) {
  const submitted = reviews
    .filter(review => review.state !== 'DISMISSED' && review.user?.login && review.submitted_at)
    .sort((a, b) => Date.parse(a.submitted_at) - Date.parse(b.submitted_at));
  return submitted.filter(request => {
    if (request.state !== 'CHANGES_REQUESTED') return false;
    return !submitted.some(later =>
      later.user.login === request.user.login &&
      later.state === 'APPROVED' &&
      later.commit_id === headSha &&
      Date.parse(later.submitted_at) > Date.parse(request.submitted_at));
  });
}

function reviewStatus(reviews, headSha) {
  const activeRequests = activeChangeRequests(reviews, headSha);
  const cladReviews = reviews.filter(review =>
    review.user?.login === 'clad-by-workbench[bot]' && review.user?.type === 'Bot' &&
    review.submitted_at && ['APPROVED', 'CHANGES_REQUESTED', 'DISMISSED'].includes(review.state)
  ).sort((a, b) => Date.parse(a.submitted_at) - Date.parse(b.submitted_at));
  const latest = cladReviews.at(-1);
  const currentApproval = Boolean(headSha && latest?.state === 'APPROVED' && latest.commit_id === headSha);
  return { passed: currentApproval && activeRequests.length === 0, currentApproval, activeRequests };
}

async function githubGet(url, token) {
  const response = await fetch(url, {
    headers: {
      authorization: `Bearer ${token}`,
      accept: 'application/vnd.github+json',
      'x-github-api-version': '2022-11-28',
    },
  });
  if (!response.ok) throw new Error(`GitHub API request failed: ${response.status} ${await response.text()}`);
  return response.json();
}

async function readAllReviews(owner, repo, number, token) {
  const reviews = [];
  for (let page = 1; ; page += 1) {
    const rows = await githubGet(`https://api.github.com/repos/${owner}/${repo}/pulls/${number}/reviews?per_page=100&page=${page}`, token);
    reviews.push(...rows);
    if (rows.length < 100) return reviews;
  }
}

async function evaluate({ owner, repo, number, token }) {
  const pr = await githubGet(`https://api.github.com/repos/${owner}/${repo}/pulls/${number}`, token);
  const reviews = await readAllReviews(owner, repo, number, token);
  return { headSha: pr.head.sha, ...reviewStatus(reviews, pr.head.sha) };
}

async function main() {
  const event = JSON.parse(fs.readFileSync(process.env.GITHUB_EVENT_PATH, 'utf8'));
  const owner = process.env.GITHUB_REPOSITORY.split('/')[0];
  const repo = process.env.GITHUB_REPOSITORY.split('/')[1];
  const number = event.pull_request?.number || event.review?.pull_request_url?.split('/').pop() || event.number;
  if (!number) throw new Error('Could not determine pull request number.');
  const result = await evaluate({ owner, repo, number, token: process.env.GITHUB_TOKEN });
  if (!result.passed) {
    const names = result.activeRequests.map(review => review.user.login).join(', ');
    console.error(`Review status gate failed on ${result.headSha}: current Clad approval: ${result.currentApproval}; unresolved change requests: ${names || "none"}.`);
    process.exitCode = 1;
    return;
  }
  console.log(`Review status gate passed on ${result.headSha}: no unresolved change requests.`);
}

if (require.main === module) main().catch(error => { console.error(error.message); process.exitCode = 1; });
module.exports = { activeChangeRequests, reviewStatus };
