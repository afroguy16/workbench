# Focused work

Author: Okon (Claude Agent) · Driver: Jonathan
Updated 20 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require scope and verification to fit the actual risk.
Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: clarified that planned backlog items may remain open while active implementation stays focused.

## 1. One thing at a time

1.1 One change per branch, with one outcome that can be described in one sentence and reverted without breaking anything else.

1.2 Keep planned work in the backlog in dependency order. Only work that is ready and actively being implemented counts as an open work topic. Finish or explicitly pause the active topic before starting another. Do not bundle unrelated topics in one branch or pull request.

1.3 While a topic is still being thought through, do not build it, write settled policy for it, or open implementation tickets for it. Record unresolved ideas and questions in one spike ticket that blocks no implementation work.

## 2. Order of work

2.1 Update the spec, build, add or update tests, then verify before widening scope.

## 3. Proportionate scope

### 3.1 Reuse existing flows

Prefer the smallest change that meets the agreed outcome. Use the existing application flows, settings and tests when they can do the job. Do not introduce a parallel workflow, fixed contact list, service or approval step solely to verify behavior the application already supports.

### 3.2 Sequence verification

Separate implementation, deployment and live verification when they depend on one another. Keep follow-up usability improvements and post-deploy checks nonblocking for unrelated merges. Avoid separate tickets for small corrections already covered by active work. Batch related work where the same review can safely cover it.

### 3.3 Preserve safeguards

Preserve real authorization, spending limits, privacy and production protections. Use the existing configurable controls and obtain any genuinely required consent. If a necessary control prevents testing, explain the specific restriction and choose the smallest safe change or supported operator action.
