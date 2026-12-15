'use strict';

const WORKFLOWS = ['review-evidence-gate.yml', 'review-status-gate.yml'];
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

function pullRequestNumber(event) {
  const number = event.pull_request?.number || event.issue?.number;
  if (!Number.isSafeInteger(number) || number < 1) throw new Error('Missing pull request number.');
  return number;
}

function selectRun(runs, number, head) {
  return runs
    .filter(run => run.event === 'pull_request' && run.head_sha === head &&
      run.pull_requests?.some(pr => pr.number === number))
    .sort((a, b) => b.id - a.id)[0];
}

async function refreshGates({ number, request, pause = sleep, attempts = 49 }) {
  const pr = await request(`/pulls/${number}`);
  if (pr.state !== 'open') return 'Pull request is closed; no refresh needed.';
  const head = pr.head.sha;
  if (!/^[a-f0-9]{40}$/.test(head)) throw new Error('Invalid pull request head.');
  const results = [];
  for (const workflow of WORKFLOWS) {
    let run;
    for (let attempt = 0; attempt < attempts; attempt++) {
      const current = await request(`/pulls/${number}`);
      if (current.state !== 'open' || current.head.sha !== head) {
        return 'Pull request changed during refresh; the new head runs its own gates.';
      }
      const list = await request(`/actions/workflows/${workflow}/runs?event=pull_request&head_sha=${head}&per_page=100`);
      run = selectRun(list.workflow_runs || [], number, head);
      if (run?.status === 'completed') break;
      run = undefined;
      if (attempt + 1 < attempts) await pause(5000);
    }
    if (!run) throw new Error(`No completed current-head pull request run found for ${workflow} on #${number}.`);
    await request(`/actions/runs/${run.id}/rerun`, { method: 'POST' });
    results.push(`${workflow}: ${run.id}`);
  }
  return `Requested original gate reruns for #${number} at ${head}: ${results.join(', ')}.`;
}

async function main() {
  const fs = require('node:fs');
  const event = JSON.parse(fs.readFileSync(process.env.GITHUB_EVENT_PATH, 'utf8'));
  if (process.env.GITHUB_EVENT_NAME === 'issue_comment' && !event.issue?.pull_request) return;
  const repo = process.env.GITHUB_REPOSITORY;
  const token = process.env.GITHUB_TOKEN;
  if (!/^[\w.-]+\/[\w.-]+$/.test(repo || '') || !token) throw new Error('Missing GitHub configuration.');
  const request = async (path, options = {}) => {
    const response = await fetch(`https://api.github.com/repos/${repo}${path}`, {
      ...options,
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
      },
    });
    if (!response.ok) throw new Error(`GitHub API ${options.method || 'GET'} ${path.split('?')[0]} returned ${response.status}.`);
    if (response.status === 201 || response.status === 204) return null;
    return response.json();
  };
  console.log(await refreshGates({ number: pullRequestNumber(event), request }));
}

if (require.main === module) main().catch(error => { console.error(error.message); process.exitCode = 1; });
module.exports = { pullRequestNumber, selectRun, refreshGates };
