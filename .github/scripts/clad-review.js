'use strict';

function stripComments(text) {
  return String(text || '').replace(/<!--[\s\S]*?-->/g, '').trim();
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

module.exports = { validateCladReview };
