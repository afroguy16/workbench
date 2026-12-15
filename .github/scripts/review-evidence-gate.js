'use strict';

const fs = require('node:fs');

const PLACEHOLDER = /(?:<[^>]*>|\b(?:TODO|TBD|FILL\s+ME\s+IN)\b|\[insert[^\]]*\])/i;

function stripComments(text) {
  return String(text || '').replace(/<!--[\s\S]*?-->/g, '').trim();
}

function section(body, title) {
  const lines = String(body || '').split(/\r?\n/);
  const start = lines.findIndex(line => line.match(/^(#{2,6})\s+(.+?)\s*$/)?.[2].toLowerCase() === title.toLowerCase());
  if (start < 0) return '';
  const startLevel = lines[start].match(/^(#{2,6})/)[1].length;
  let end = start + 1;
  while (end < lines.length) {
    const level = lines[end].match(/^(#{2,6})\s+/)?.[1].length;
    if (level && level <= startLevel) break;
    end += 1;
  }
  return stripComments(lines.slice(start + 1, end).join('\n'));
}

function isMeaningful(value) {
  const text = stripComments(value);
  return Boolean(text) && !PLACEHOLDER.test(text);
}

function parseSuccessCriteria(ticketBody) {
  const text = section(ticketBody, 'Success criteria');
  const rows = [];
  for (const line of text.split(/\r?\n/)) {
    const match = line.match(/^\s*[-*]\s*(?:\*\*)?(C\d+)\s*(?:[:.)-]|—)\s*(.*?)(?:\*\*)?\s*$/i);
    if (match) rows.push({ id: match[1].toUpperCase(), text: match[2].replace(/\*+$/g, '').trim(), line });
  }
  return { text, rows };
}

function criterionKey(id, issueNumber) {
  return `${id.toUpperCase()} (#${issueNumber})`;
}

function validateTicketCriteria(ticketIssues, issueNumbers) {
  const errors = [];
  const criteria = [];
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
    const successCriteria = parseSuccessCriteria(ticket.body);
    if (!successCriteria.rows.length) {
      errors.push(`Ticket #${issueNumber} has no readable Success criteria with C IDs.`);
      continue;
    }
    const ids = successCriteria.rows.map(row => row.id);
    if (new Set(ids).size !== ids.length) {
      errors.push(`Ticket #${issueNumber} has duplicate Success criteria IDs.`);
    }
    if (ids.some((id, index) => id !== `C${index + 1}`)) {
      errors.push(`Ticket #${issueNumber} Success criteria IDs must run in order from C1 without gaps.`);
    }
    for (const row of successCriteria.rows) {
      if (!isMeaningful(row.text)) errors.push(`Ticket #${issueNumber} ${row.id} is empty or still a placeholder.`);
      criteria.push({ id: criterionKey(row.id, issueNumber), text: row.text, issueNumber });
    }
  }
  return { errors, criteria };
}

function validateDescriptionGate({ pullRequest, tickets = [] }) {
  const bodyCheck = validatePullRequestBody(pullRequest.body);
  const ticketCheck = validateTicketCriteria(tickets, bodyCheck.issueNumbers);
  bodyCheck.criteria = ticketCheck.criteria;
  return [
    ...bodyCheck.errors,
    ...ticketCheck.errors,
    ...validateTestCriterionReferences(bodyCheck.tests.rows, ticketCheck.criteria, bodyCheck.issueNumbers),
  ];
}

function parseTestSteps(body) {
  const text = section(body, 'How to test');
  const rows = [];
  for (const line of text.split(/\r?\n/)) {
    const match = line.match(/^\s*[-*]\s*\[([ xX])\]\s*(T\d+)\s*[:.)-]?\s*(.*)$/i);
    if (match) {
      const covers = [...match[3].matchAll(/\b(C\d+)\s*\(#(\d+)\)/gi)].map(item => criterionKey(item[1], item[2]));
      rows.push({ id: match[2].toUpperCase(), checked: match[1].toLowerCase() === 'x', text: match[3].trim(), covers, line });
    }
  }
  return { text, rows };
}

function validateTestCriterionReferences(testRows, ticketCriteria, issueNumbers) {
  const errors = [];
  const known = new Set(ticketCriteria.map(item => item.id));
  for (const row of testRows) {
    for (const covered of row.covers) {
      if (!known.has(covered)) errors.push(`${row.id} references ${covered}, which is not a criterion on its linked tickets.`);
    }
    const ticketRefs = [...row.text.matchAll(/\bC\d+\s*\(#(\d+)\)/gi)].map(item => item[1]);
    for (const issueNumber of ticketRefs) {
      if (!issueNumbers.includes(issueNumber)) errors.push(`${row.id} references ticket #${issueNumber}, which is not linked in Ticket.`);
    }
  }
  return errors;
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

function linkedIssueNumbers(body) {
  return [...new Set([...section(body, 'Ticket').matchAll(/#(\d+)\b/g)].map(match => match[1]))];
}

function validatePullRequestBody(body) {
  const errors = [];
  const required = ['Ticket', 'Problem', 'Result', 'Spec', 'Verification', 'How to test', 'Author and driver'];
  for (const title of required) {
    if (!isMeaningful(section(body, title))) errors.push(`PR description is missing a completed “${title}” section.`);
  }
  if (!signedByAgent(body)) errors.push('PR description needs a completed Author/Driver attribution line.');

  for (const title of ['Checks run', 'Checks not run']) {
    if (!isMeaningful(section(body, title))) errors.push(`Verification must include a completed “${title}” subsection.`);
  }
  for (const title of ['Spec', 'Checks run', 'Checks not run']) {
    const text = section(body, title);
    if (/^None\b/i.test(text) && !/^None:\s*\S.+/i.test(text)) errors.push(`“${title}” must explain why it is not applicable after “None:”.`);
  }

  const ticketText = section(body, 'Ticket');
  const issueNumbers = linkedIssueNumbers(body);
  if (!issueNumbers.length && !/^None:\s*\S.+/i.test(ticketText)) {
    errors.push('Ticket must link the applicable tickets or state “None:” with a reason.');
  }

  const tests = parseTestSteps(body);
  const testIds = tests.rows.map(row => row.id);
  if (new Set(testIds).size !== testIds.length) errors.push('How to test IDs must be unique.');
  if (!testIds.length && !/^None:\s*no user-facing behavior\b/i.test(tests.text)) {
    errors.push('How to test must list T procedures or state “None: no user-facing behavior”.');
  }
  for (const row of tests.rows) {
    if (!isMeaningful(row.text)) errors.push(`Test step ${row.id} is empty or still a placeholder.`);
    if (!/\bEnvironment:\s*[^|;]+/i.test(row.text)) errors.push(`${row.id} must name its test environment.`);
    if (!/\b(?:Setup\/role|Role\/setup):\s*[^|;]+/i.test(row.text)) errors.push(`${row.id} must name its required setup or role.`);
  }
  return { errors, testIds, tests, issueNumbers };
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
    if (!/^(?:C\d+\s+\(#\d+\)|T\d+|N\/?A)$/i.test(row.id)) errors.push(`Evidence row ID “${row.id}” must be a qualified C ID, T ID, or N/A.`);
    if (!/^(?:Met|Not met|Unverified)$/i.test(row.status)) errors.push(`${row.id} has an invalid evidence status.`);
    if (!isMeaningful(row.evidence)) errors.push(`${row.id} is missing usable evidence.`);
    if (/^Met$/i.test(row.status)) errors.push(...validateEvidenceSourceVersion(row, pullRequest));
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

function validateEvidenceSourceVersion(row, pullRequest) {
  const errors = [];
  const source = row.evidence.match(/\bSource:\s*([^|;]+?)(?=\s*;\s*Version:|$)/i)?.[1]?.trim();
  const version = row.evidence.match(/\bVersion:\s*(head|baseline):([0-9a-f]{40})\b/i);
  if (!source || !isMeaningful(source)) errors.push(`${row.id} evidence must identify its source with “Source: ...”.`);
  if (!version) {
    errors.push(`${row.id} evidence must identify a full source revision with “Version: head:<SHA>” or “Version: baseline:<SHA>”.`);
  } else if (version[1].toLowerCase() === 'head' && version[2].toLowerCase() !== pullRequest.head.sha.toLowerCase()) {
    errors.push(`${row.id} current-code evidence names a head different from the reviewed PR head.`);
  } else if (/^T\d+$/i.test(row.id) && (version[1].toLowerCase() !== 'head' || version[2].toLowerCase() !== pullRequest.head.sha.toLowerCase())) {
    errors.push(`${row.id} test evidence must name the current PR head with “Version: head:${pullRequest.head.sha}”.`);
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

function validateCladReview(review) {
  const errors = [];
  if (review.user?.login !== 'clad-by-workbench[bot]' || review.user?.type !== 'Bot') {
    errors.push('Official review must be submitted by Clad by Workbench.');
  }
  const matches = [...String(review.body || '').matchAll(/<!--\s*workbench-reviewer:\s*(\{[^\n]*?\})\s*-->/g)];
  let attribution;
  try { if (matches.length === 1) attribution = JSON.parse(matches[0][1]); } catch {}
  const signature = stripComments(review.body).split(/\r?\n/, 1)[0].match(/^Author: (.+?) · Driver: (.+)$/);
  const authorMatches = signature && typeof attribution?.agent === 'string' &&
    (signature[1] === attribution.agent || (signature[1].startsWith(attribution.agent + ' (') && signature[1].endsWith(')')));
  if (!attribution || attribution.role !== 'Reviewer' || !attribution.agent || !attribution.driver ||
      !authorMatches || signature[2] !== attribution.driver) {
    errors.push('Clad review attribution must identify the matching reviewer, agent and driver.');
  }
  if (review.state !== 'APPROVED') errors.push('An approved review record must have GitHub state APPROVED from Clad.');
  return errors;
}

function validateEvidenceGate({ pullRequest, reviews, comments, unresolvedThreads, tickets = [] }) {
  const bodyCheck = validatePullRequestBody(pullRequest.body);
  const ticketCheck = validateTicketCriteria(tickets, bodyCheck.issueNumbers);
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
    errors.push(...parseReviewRecord(latestReview.body, pullRequest, ticketCheck.criteria.map(item => item.id), bodyCheck.testIds));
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
  const issueNumbers = linkedIssueNumbers(pullRequest.body);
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
  linkedIssueNumbers,
  parseSuccessCriteria,
  parseEvidenceTable,
  parseTestSteps,
  validateTicketCriteria,
  agentName,
  validateDescriptionGate,
  validateEvidenceGate,
  validatePullRequestBody,
};
