# Enforcement

Author: Okon (Claude Agent) · Driver: Jonathan

## 1. Purpose

1.1 A rule that nobody checks is a suggestion. This page says how every policy in this repository is checked, who answers for the check, and what happens when a rule is broken.

1.2 This page owns the tags and the register. Other policy pages link here and do not repeat them.

## 2. Tags

2.1 Every rule carries exactly one tag. There is no advisory tag, so no rule can be read as optional.

2.2 **Blocking.** A machine check fails the pull request and it cannot merge. Used where a rule can be checked from the diff or the pull request text.

2.3 **Reviewed.** The reviewer must write met, not met, or not applicable for the rule in the verdict. A review with an unanswered item is incomplete and cannot approve. Used where a rule needs judgement.

2.4 **Audited.** A scanner checks merged work and opens a ticket for each breach. Used where a rule cannot be checked before the merge, and as the second line behind Reviewed.

2.5 A rule that nothing can check yet is tagged **Not yet enforceable**, and a ticket for the missing check is named beside it. This is the only way a gap is allowed, and it is visible.

2.6 Until a Blocking check exists, the rule is enforced as Reviewed and Audited. No rule is ever without a check.

## 3. Applicability

3.1 Each rule in the register says who and when it applies, such as "agents, every pull request" or "pull requests that change the interface".

3.2 Applicability is decided by checkable facts: the files a change touches, the kind of change, who wrote it. It is never decided by the author's opinion.

3.3 A rule applies unless the register says otherwise.

3.4 An author who believes a rule does not apply writes "not applicable" in the pull request with the reason. The reviewer accepts or rejects it in the verdict. An unaccepted claim counts as not met.

## 4. Who answers

4.1 The author answers for the work: the pull request lists which rules were checked and how (see [pull requests and review](pull-requests-and-review.md)).

4.2 The reviewer answers for the verdict. For each Reviewed rule that applies, the verdict says met, not met, or not applicable with a reason. For each Blocking rule, the reviewer confirms the check ran and was not skipped.

4.3 The scanner answers for the audit. It runs on a schedule and after each merge, and compares merged work with the register.

4.4 A breach is recorded as a ticket against the author. If a reviewer passed it, the ticket also names the reviewer. A reviewer who waves a breach through is called out the same as the author who made it.

4.5 A breach ticket says which rule, where, who wrote it, who reviewed it, and what fixes it. It is fixed, not closed with a note.

## 5. Limits

5.1 While agents and reviewers post under one account, the platform cannot tell them apart, so "the reviewer is not the author" cannot be checked by a machine. Until the reviewer has its own identity, that rule is Reviewed and Audited and is not Blocking.

5.2 Branch protection is the platform's own enforcement. It is Blocking and stays in place (see the [rulesets](../rulesets/README.md)).

## 6. Register

6.1 Each row is one rule or group of rules. "Target" is the tag the rule is moving to. "Today" is how it is enforced now. "Applies to" is the checkable scope.

| Page | Rule | Target | Today | Applies to |
| --- | --- | --- | --- | --- |
| [Page intake](page-intake.md) | 3.2 to 3.4 no secrets, hosts or third-party names | Blocking | Reviewed, Audited | every change |
| [Page intake](page-intake.md) | 3.5 to 3.7 roles, private references, truth | Reviewed | Reviewed, Audited | every page |
| [Secrets and keys](secrets-and-keys.md) | 1.1, 1.2 nothing committed or logged | Blocking | Reviewed, Audited; platform secret and push protection is Blocking | every change |
| [Secrets and keys](secrets-and-keys.md) | 1.3, 1.4, 2.1 to 2.3 handling | Reviewed | Reviewed, Audited | agents and owners |
| [Agent authorship](agent-authorship.md) | 2.1, 3.1 author line present | Blocking | Reviewed, Audited | text written by an agent |
| [Agent authorship](agent-authorship.md) | 4.1, 4.2 updates keep the original author | Reviewed | Reviewed, Audited | edits to existing documents |
| [Documentation style](documentation-style.md) | 1.1 numbered sections, 1.2 labelled figures | Blocking | Reviewed, Audited | pages |
| [Documentation style](documentation-style.md) | 1.3, 2.x, 3.x, 4.x, 5.1, 6.1 | Reviewed | Reviewed, Audited | pages |
| [Ticket brief](ticket-brief.md) | 2.1, 3.1 to 3.6 prefix, number and headings | Blocking | Reviewed, Audited | tickets |
| [Ticket brief](ticket-brief.md) | 4.x ready, corrections, no long-running parent | Reviewed | Reviewed, Audited | tickets |
| [How work moves](how-work-moves.md) | 1.x path, 2.2 limit | Reviewed | Reviewed, Audited | tickets and pull requests |
| [How work moves](how-work-moves.md) | 2.1 nobody moves a card by hand | Audited | Audited | board |
| [Focused work](focused-work.md) | 1.x, 2.1, 3.x | Reviewed | Reviewed, Audited | every pull request |
| [Pull requests and review](pull-requests-and-review.md) | 1.1 no direct push, 3.1 review before merge | Blocking | Blocking (branch ruleset) | default branch |
| [Pull requests and review](pull-requests-and-review.md) | 1.2, 1.3 branch and commit names, 2.2 template sections | Blocking | Reviewed, Audited | every pull request |
| [Pull requests and review](pull-requests-and-review.md) | 2.3, 3.2 to 3.6 evidence, verdict | Reviewed | Reviewed, Audited | every pull request |
| [Pull requests and review](pull-requests-and-review.md) | reviewer is not the author | Not yet enforceable | Reviewed, Audited | every pull request |
| [Automatic checks](automatic-checks.md) | 2.x, 3.1, 3.2 checks run and are green | Blocking | Reviewed, Audited | pull requests where checks exist |
| [Testing](testing.md) | 1.x to 3.x | Reviewed | Reviewed, Audited | pull requests that change behaviour or tests |
| [Testing](testing.md) | 4.x failures | Reviewed | Reviewed, Audited | pull requests that touch a failing test |
| [Safe boundaries](safe-boundaries.md) | 1.x, 2.x | Audited | Reviewed, Audited | every change |
| [Root cause first](root-cause-first.md) | 1.x | Reviewed | Reviewed, Audited | every fix |
| [No spec drift](no-spec-drift.md) | 1.1 to 1.3 | Reviewed | Reviewed, Audited | pull requests that change the product |

## 7. Building the checks

7.1 Each step below is its own ticket. None is a parent of the others.

7.2 Review checklist: the pull request template lists every Reviewed rule so the verdict answers each one.

7.3 First Blocking checks: a shared workflow for author lines, intake patterns, branch and commit format, template sections and numbered headings.

7.4 Required checks: the workflow is made required in the default branch ruleset.

7.5 Scanner and breach tickets: an agent audits merged work against the register and opens breach tickets.

7.6 Reviewer identity: the reviewer gets an account of its own so independence can be checked.

7.7 When a step lands, the "Today" column of the register is updated in the same pull request (see [no spec drift](no-spec-drift.md)).
