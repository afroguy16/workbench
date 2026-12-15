'use strict';

const fs = require('node:fs');
const { validateCladReview } = require('./clad-review');

const PLACEHOLDER = /(?:<[^>]*>|\b(?:TODO|TBD|FILL\s+ME\s+IN)\b|\[insert[^\]]*\])/i;

function stripComments(text) {
  return String(text || '').replace(/<!--[\s\S]*?-->/g, '').trim();
}

function section(body, title) {
  const lines = String(body || '').split(/\r?\n/);
  const start = lines.findIndex(line => line.match(/^#{2,6}\s+(.+?)\s*$/)?.[1].toLowerCase() === title.toLowerCase());
  if (start < 0) return '';
  let end = start + 1;
  while (end < lines.length && !/^#{2,6}\s+/.test(lines[end])) end += 1;
  return stripComments(lines.slice(start + 1, end).join('\n'));
}

function isMeaningful(value) {
  const text = stripComments(value);
  return Boolean(text) && !PLACEHOLDER.test(text);
}

function parseCriteria(body) {
  const text = section(body, 'Acceptance criteria');
  const rows = [];
  for (const line of text.split(/\r?\n/)) {
    const match = line.match(/^\s*[-*]\s*(C\d+)\s*[:.)-]?\s*(.*)$/i);
    if (match) rows.push({ id: match[1].toUpperCase(), text: match[2].trim(), line });
  }
  return { text, rows };
}

function parseDoneWhen(ticketBody) {
  const text = section(ticketBody, 'Done when');
  const rows = [];
  for (const line of text.split(/\r?\n/)) {
    const match = line.match(/^\s*[-*]\s+(?:\[[ xX]\]\s*)?(.+?)\s*$/);
    if (match) rows.push(match[1]);
  }
  return { text, rows };
}

function normalizeCriterion(text) {
  return String(text || '')
    .replace(/^\s*\(#\d+\)\s*[:.)-]?\s*/, '')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/[`*_~]/g, '')
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim()
    .toLowerCase();
}

function validateTicketCriteria(ticketIssues, criteriaRows, issueNumbers) {
  const errors = [];
  for (const issueNumber of issueNumbers) {
    const ticket = ticketIssues.find(item => String(item.number) === String(issueNumber));
    if (!ticket) {
      errors.push(`Linked ticket #${issueNumber} could not be read.`);
      continue;
    }
    if (ticket.pull_request) {
      errors.push(`#${issueNumber} is a pull request, not a ticket.`);
      continue;
    }
    const doneWhen = parseDoneWhen(ticket.body);
    if (!doneWhen.rows.length) {
      errors.push(`Ticket #${issueNumber} has no readable Done when criteria.`);
      continue;
    }
    const listed = criteriaRows
      .filter(row => row.line.includes(`#${issueNumber}`))
      .map(row => normalizeCriterion(row.text));
    const expected = doneWhen.rows.map(normalizeCriterion);
    if (listed.length !== expected.length) {
      errors.push(`Acceptance criteria list ${listed.length} of ${expected.length} Done when points for ticket #${issueNumber}.`);
      continue;
    }
    const remaining = [...listed];
    for (const criterion of expected) {
      const index = remaining.indexOf(criterion);
      if (index < 0) {
        errors.push(`Acceptance criteria do not reproduce every Done when point from ticket #${issueNumber}.`);
        break;
      }
      remaining.splice(index, 1);
    }
  }
  return errors;
}

function validateDescriptionGate({ pullRequest, tickets = [] }) {
  const bodyCheck = validatePullRequestBody(pullRequest.body);
  return [
    ...bodyCheck.errors,
    ...validateTicketCriteria(tickets, bodyCheck.criteriaRows, bodyCheck.issueNumbers),
  ];
}

function parseTestSteps(body) {
  const text = section(body, 'How to test');
  const rows = [];
  for (const line of text.split(/\r?\n/)) {
    const match = line.match(/^\s*[-*]\s*\[([ xX])\]\s*(T\d+)\s*[:.)-]?\s*(.*)$/i);
    if (match) rows.push({ id: match[2].toUpperCase(), checked: match[1].toLowerCase() === 'x', text: match[3].trim(), line });
  }
  return { text, rows };
}

function parseEvidenceTable(body) {
  const lines = String(body || '').split(/\r?\n/);
  const headerIndex = lines.findIndex(line => {
    if (!line.trim().startsWith('|')) return false;
    const cells = line.split('|').map(cell => cell.trim().toLowerCase()).filter(Boolean);
    return cells.some(cell => /^(requirement id|ticket or test item)$/.test(cell)) &&
      cells.includes('status') && cells.includes('evidence');
  });
  if (headerIndex < 0) return { found: false, rows: [] };

  const headers = lines[headerIndex].split('|').map(cell => cell.trim().toLowerCase()).filter(Boolean);
  const idIndex = headers.findIndex(cell => /^(requirement id|ticket or test item)$/.test(cell));
  const statusIndex = headers.indexOf('status');
  const evidenceIndex = headers.indexOf('evidence');
  const rows = [];
  for (let index = headerIndex + 2; index < lines.length && lines[index].trim().startsWith('|'); index += 1) {
    const cells = lines[index].split('|').map(cell => cell.trim());
    cells.shift();
    cells.pop();
    if (cells.length <= Math.max(idIndex, statusIndex, evidenceIndex)) continue;
    const id = cells[idIndex].replace(/`/g, '').trim().toUpperCase();
    if (!id || /^:?-{2,}:?$/.test(id)) continue;
    rows.push({ id, status: cells[statusIndex].replace(/`/g, '').trim(), evidence: cells[evidenceIndex].trim(), line: lines[index] });
  }
  return { found: true, rows };
}

function signedByAgent(body) {
  const line = stripComments(body).split(/\r?\n/).find(item => /^Author:\s*/i.test(item));
  return Boolean(line && /^Author:\s*\S.+\s+·\s+Driver:\s*\S.+$/i.test(line) && !PLACEHOLDER.test(line));
}

function agentName(body) {
  const line = stripComments(body).split(/\r?\n/).find(item => /^Author:\s*/i.test(item));
  return line?.match(/^Author:\s*(.+?)\s+·\s+Driver:/i)?.[1]?.trim() || null;
}

function validatePullRequestBody(body) {
  const errors = [];
  const required = ['Ticket(s)', 'Problem', 'Result', 'Acceptance criteria', 'Spec changed', 'Checks run', 'Checks not run', 'How to test'];
  for (const title of required) {
    if (!isMeaningful(section(body, title))) errors.push(`PR description is missing a completed “${title}” section.`);
  }
  if (!signedByAgent(body)) errors.push('PR description needs a completed Author/Driver attribution line.');

  const ticketText = section(body, 'Ticket(s)');
  const issueNumbers = [...new Set([...ticketText.matchAll(/#(\d+)\b/g)].map(match => match[1]))];
  const criteria = parseCriteria(body);
  const criterionIds = criteria.rows.map(row => row.id);
  if (new Set(criterionIds).size !== criterionIds.length) errors.push('Acceptance criterion IDs must be unique.');
  if (!criterionIds.length && !/^N\/?A\s*[:.-].+/i.test(criteria.text)) {
    errors.push('Acceptance criteria must list each ticket criterion as C1, C2, etc., or give a reason for N/A.');
  }
  for (const issueNumber of issueNumbers) {
    if (!criteria.rows.some(row => row.line.includes(`#${issueNumber}`))) {
      errors.push(`Acceptance criteria must include at least one C item referencing ticket #${issueNumber}.`);
    }
  }
  for (const row of criteria.rows) {
    if (!isMeaningful(row.text)) errors.push(`Acceptance criterion ${row.id} is empty or still a placeholder.`);
  }

  const tests = parseTestSteps(body);
  const testIds = tests.rows.map(row => row.id);
  if (new Set(testIds).size !== testIds.length) errors.push('How to test IDs must be unique.');
  if (!testIds.length && !/^N\/?A\s*[:.-].+/i.test(tests.text)) {
    errors.push('How to test must list checked test steps with T IDs, or give a reason for N/A.');
  }
  for (const row of tests.rows) {
    if (!isMeaningful(row.text)) errors.push(`Test step ${row.id} is empty or still a placeholder.`);
    if (!/\bEnvironment:\s*[^|;]+/i.test(row.text)) errors.push(`${row.id} must name its test environment.`);
    if (!/\b(?:Setup\/role|Role\/setup):\s*[^|;]+/i.test(row.text)) errors.push(`${row.id} must name its required setup or role.`);
  }
  return { errors, criterionIds, testIds, tests, issueNumbers, criteriaRows: criteria.rows };
}

function parseReviewRecord(body, pullRequest, criterionIds, testIds) {
  const errors = [];
  const text = String(body || '');
  const baseSha = pullRequest.base.sha;
  const headSha = pullRequest.head.sha;
  if (!new RegExp(`^Base SHA:\\s*${baseSha}\\s*$`, 'mi').test(text)) errors.push('Review record must name the current base SHA.');
  if (!new RegExp(`^Head SHA:\\s*${headSha}\\s*$`, 'mi').test(text)) errors.push('Review record must name the current head SHA.');
  if (!signedByAgent(stripComments(text).split(/\r?\n/)[0])) errors.push('Review record must begin with a completed Author/Driver attribution line before the SHAs.');
  if (!/^Review verdict:\s*approved\s*$/mi.test(text)) errors.push('Latest reviewer record must state “Review verdict: approved”.');

  const table = parseEvidenceTable(text);
  if (!table.found) errors.push('Review record is missing the Requirement ID / Status / Evidence table.');
  const rowById = new Map();
  for (const row of table.rows) {
    if (rowById.has(row.id)) errors.push(`Review record contains duplicate evidence rows for ${row.id}.`);
    rowById.set(row.id, row);
    if (!/^(?:C\d+|T\d+|N\/?A)$/i.test(row.id)) errors.push(`Evidence row ID “${row.id}” must be a C ID, T ID, or N/A.`);
    if (!/^(?:Met|Not met|Unverified)$/i.test(row.status)) errors.push(`${row.id} has an invalid evidence status.`);
    if (!isMeaningful(row.evidence)) errors.push(`${row.id} is missing usable evidence.`);
    if (!/^Met$/i.test(row.status)) errors.push(`${row.id} is not marked Met.`);
  }
  for (const id of [...criterionIds, ...testIds]) {
    const row = rowById.get(id);
    if (!row) {
      errors.push(`Review record is missing an evidence row for ${id}.`);
      continue;
    }
  }
  return errors;
}

function parseTestedIds(commentBody) {
  const firstLine = String(commentBody || '').split(/\r?\n/, 1)[0];
  const match = firstLine.match(/^Tested:\s*(.+)$/i);
  return match ? [...match[1].matchAll(/\b(T\d+)\b/gi)].map(item => item[1].toUpperCase()) : [];
}

function validateTestComments(comments, testIds, headSha) {
  const errors = [];
  for (const id of testIds) {
    const covered = comments.some(comment => {
      const body = String(comment.body || '');
      return parseTestedIds(body).includes(id) &&
        new RegExp(`^Head SHA:\\s*${headSha}\\s*$`, 'mi').test(body) &&
        /^Environment:\s*\S.+$/mi.test(body) &&
        signedByAgent(body);
    });
    if (!covered) errors.push(`${id} needs a standalone signed test comment for head ${headSha} with its environment.`);
  }
  return errors;
}

function validateEvidenceGate({ pullRequest, reviews, comments, unresolvedThreads, tickets = [] }) {
  const bodyCheck = validatePullRequestBody(pullRequest.body);
  const errors = validateDescriptionGate({ pullRequest, tickets });
  if (pullRequest.draft) return errors;

  for (const row of bodyCheck.tests.rows) {
    if (!row.checked) errors.push(`${row.id} must be checked after a signed test record is posted.`);
  }

  if (unresolvedThreads > 0) errors.push(`${unresolvedThreads} review thread(s) remain unresolved.`);

  const authorAgent = agentName(pullRequest.body);
  const submittedReviews = reviews
    .filter(review => review.submitted_at && agentName(review.body) && agentName(review.body) !== authorAgent)
    .sort((left, right) => new Date(left.submitted_at) - new Date(right.submitted_at));
  const latestReview = submittedReviews.at(-1);
  if (!latestReview) {
    errors.push('A reviewer other than the PR author must submit the structured review record.');
  } else {
    errors.push(...validateCladReview(latestReview));
    if (latestReview.state === 'DISMISSED') errors.push('The latest reviewer record was dismissed.');
    if (latestReview.state === 'CHANGES_REQUESTED') errors.push('The latest reviewer verdict requests changes.');
    if (latestReview.commit_id !== pullRequest.head.sha) errors.push('The latest review is not for the current PR head.');
    errors.push(...parseReviewRecord(latestReview.body, pullRequest, bodyCheck.criterionIds, bodyCheck.testIds));
  }
  errors.push(...validateTestComments(comments, bodyCheck.testIds, pullRequest.head.sha));
  return errors;
}

async function requestJson(url, token, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: {
      Accept: 'application/vnd.github+json',
      Authorization: `Bearer ${token}`,
      'X-GitHub-Api-Version': '2022-11-28',
      ...(options.headers || {}),
    },
  });
  if (!response.ok) throw new Error(`GitHub API request failed (${response.status}): ${await response.text()}`);
  return response.json();
}

async function listAll(url, token) {
  const items = [];
  for (let page = 1; page <= 10; page += 1) {
    const separator = url.includes('?') ? '&' : '?';
    const batch = await requestJson(`${url}${separator}per_page=100&page=${page}`, token);
    items.push(...batch);
    if (batch.length < 100) return items;
  }
  throw new Error('GitHub API pagination exceeded 1,000 records.');
}

async function listReviewThreads(owner, repo, number, token) {
  const query = `query($owner:String!,$repo:String!,$number:Int!,$cursor:String){
    repository(owner:$owner,name:$repo){pullRequest(number:$number){
      reviewThreads(first:100,after:$cursor){nodes{isResolved} pageInfo{hasNextPage endCursor}}
    }}
  }`;
  let cursor = null;
  let unresolved = 0;
  do {
    const result = await requestJson('https://api.github.com/graphql', token, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query, variables: { owner, repo, number, cursor } }),
    });
    if (result.errors?.length) throw new Error(`GitHub GraphQL request failed: ${result.errors.map(error => error.message).join('; ')}`);
    const page = result.data.repository.pullRequest.reviewThreads;
    unresolved += page.nodes.filter(thread => !thread.isResolved).length;
    cursor = page.pageInfo.hasNextPage ? page.pageInfo.endCursor : null;
  } while (cursor);
  return unresolved;
}

function usesSuccessCriteriaFormat(body) {
  return /^#{2,6}\s+Ticket\s*$/im.test(String(body || ''));
}

async function run() {
  const token = process.env.GITHUB_TOKEN;
  const [owner, repo] = String(process.env.GITHUB_REPOSITORY || '').split('/');
  const eventName = process.env.GITHUB_EVENT_NAME;
  const event = JSON.parse(fs.readFileSync(process.env.GITHUB_EVENT_PATH, 'utf8'));
  if (eventName === 'issue_comment' && !event.issue?.pull_request) {
    console.log('Not a pull request comment; no review gate applies.');
    return;
  }
  const number = event.pull_request?.number || event.review?.pull_request?.number || event.issue?.number;
  if (!token || !owner || !repo || !number) throw new Error('Could not identify the repository, PR, or GitHub token.');

  const root = `https://api.github.com/repos/${owner}/${repo}`;
  const pullRequest = await requestJson(`${root}/pulls/${number}`, token);
  if (usesSuccessCriteriaFormat(pullRequest.body)) {
    await require('./review-scope-gate').run();
    return;
  }
  const issueNumbers = [...section(pullRequest.body, 'Ticket(s)').matchAll(/#(\d+)\b/g)].map(match => match[1]);
  const tickets = await Promise.all(issueNumbers.map(issueNumber => requestJson(`${root}/issues/${issueNumber}`, token)));
  if (process.env.GATE_MODE === 'description') {
    const errors = validateDescriptionGate({ pullRequest, tickets });
    if (errors.length) {
      for (const error of errors) console.error(`::error::${error}`);
      process.exitCode = 1;
      return;
    }
    console.log(`PR description gate passed for PR #${number}.`);
    return;
  }
  const [reviews, comments, unresolvedThreads] = await Promise.all([
    listAll(`${root}/pulls/${number}/reviews`, token),
    listAll(`${root}/issues/${number}/comments`, token),
    listReviewThreads(owner, repo, number, token),
  ]);
  const errors = validateEvidenceGate({ pullRequest, reviews, comments, unresolvedThreads, tickets });
  if (errors.length) {
    for (const error of errors) console.error(`::error::${error}`);
    process.exitCode = 1;
    return;
  }
  console.log(`Review evidence gate passed for PR #${number} at head ${pullRequest.head.sha}.`);
}

if (require.main === module) run().catch(error => {
  console.error(`::error::${error.message}`);
  process.exitCode = 1;
});

module.exports = {
  usesSuccessCriteriaFormat,
  parseCriteria,
  parseDoneWhen,
  parseEvidenceTable,
  parseTestSteps,
  validateTicketCriteria,
  agentName,
  validateDescriptionGate,
  validateEvidenceGate,
  validatePullRequestBody,
};
