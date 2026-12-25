---
name: self-hosted-runners
description: Provision, adopt, verify, measure, monitor, recover, roll back, and decommission isolated, repository-restricted self-hosted GitHub Actions runners using the Workbench runner kit and guide. Load when moving eligible CI or review-gate jobs off shared GitHub-hosted Actions minutes or operating an existing isolated runner slot.
---

# Self-hosted runners skill

Author: Dapo (Antigravity Agent) · Driver: Jonathan

Use this workflow to take an adopting repository end to end from prerequisites and eligibility checks through provisioning, verification, ongoing operations, rollback, and decommissioning. Follow the linked canonical sections of [the self-hosted runners guide](../../docs/self-hosted-runners.md) and [the runner kit README](../../runners/self-hosted/README.md) for detailed procedures, commands, and configuration instead of copying them.

## 1. Check prerequisites and job eligibility

- Confirm an owner-approved Linux host or VM and permission to register repository-restricted runners and edit workflows in the adopting repository. Verify host capabilities and headroom against [host requirements](../../docs/self-hosted-runners.md#31-host-requirements).
- Review the isolation contract in [execution boundary](../../docs/self-hosted-runners.md#21-execution-boundary) and classify every workflow in the adopting repository using [eligible and excluded jobs](../../docs/self-hosted-runners.md#22-eligible-and-excluded-jobs). Keep production deployment workflows, `pull_request_target`, write-capable PAT automation, and untrusted public-fork pull requests off the isolated PR runner; if adopting a break-glass dev/staging deploy runner, provision it separately per [separate locked-down deploy runner](../../docs/self-hosted-runners.md#36-separate-locked-down-devstaging-deploy-runner-repo-deploy).
- Capture the pre-adoption baseline before modifying any workflow by recording the baseline fields in [measuring before and after usage](../../docs/self-hosted-runners.md#6-measuring-before-and-after-usage).

## 2. Provision and register the isolated runner

- Request that the account or credential owner create a least-privilege, single-repository credential and store it host-only (`0600 root:root`) outside containers and repositories per [secrets and keys](../../policies/secrets-and-keys.md) and [repository-scoped credential](../../docs/self-hosted-runners.md#32-repository-scoped-credential).
- Review the kit components in [runner kit files](../../runners/self-hosted/README.md#1-files) and set labels, concurrency, CPU, memory, PID, and disk-floor caps per [runner labels and resource limits](../../docs/self-hosted-runners.md#33-runner-labels-and-resource-limits).
- Build the runner image, validate configuration without contacting GitHub, apply the network egress fence, and enable the systemd unit following [build and install](../../docs/self-hosted-runners.md#34-build-and-install).
- Confirm the kit checks pass locally per [running automated checks](../../runners/self-hosted/README.md#2-running-automated-checks) and [automated configuration checks](../../docs/self-hosted-runners.md#7-automated-configuration-checks).

## 3. Adopt in the target repository

- On a focused branch in the adopting repository, update only eligible read-only jobs using [workflow configuration](../../docs/self-hosted-runners.md#41-workflow-configuration).
- Preserve exact workflow names, required check names, triggers, permissions, and checkout refs so branch protections and review-gate refreshes behave identically. Use the repository variable toggle when instant zero-diff rollback is desired.

## 4. Verify behavior and record before-and-after metrics

- Open a disposable or draft pull request and run every passing, failing CI, review-gate, and excluded-workflow check in [verification checklist](../../docs/self-hosted-runners.md#42-verification-checklist). Confirm moved jobs execute on distinct ephemeral runners with empty hosted billing (`"billable": {}`) while excluded workflows remain on hosted runners.
- Complete the before-and-after record in [measuring before and after usage](../../docs/self-hosted-runners.md#6-measuring-before-and-after-usage), reporting remaining hosted usage and runner host capacity separately.

## 5. Monitor availability and concurrency

- Run the JSON health check and watch concurrency, disk headroom, and online runner status per [availability monitoring](../../docs/self-hosted-runners.md#51-availability-monitoring).
- Confirm queue serialization and the disk-floor circuit breaker match host capacity per [concurrency and backpressure](../../docs/self-hosted-runners.md#52-concurrency-and-backpressure).

## 6. Recover from failures

When a job container OOMs, exits non-zero, times out, loses firewall rules, or fails JIT registration, apply the matching recovery step in [failure recovery](../../docs/self-hosted-runners.md#53-failure-recovery).

## 7. Roll back to GitHub-hosted runners

Test rollback during pilot adoption and execute the same procedure during any host incident by following [rollback to GitHub-hosted runners](../../docs/self-hosted-runners.md#54-rollback-to-github-hosted-runners). Confirm the next pull request or dispatched CI run executes on `ubuntu-latest` with all required check names intact.

## 8. Decommission and clean up

When retiring a runner slot permanently, stop the supervisor, confirm zero running containers or ephemeral volumes, remove the egress fence and isolated bridge if unused, verify no stale runner remains in GitHub settings, and hand token revocation and host credential-file removal to the account or credential owner per [cleanup and decommissioning](../../docs/self-hosted-runners.md#35-cleanup-and-decommissioning) and [secrets and keys](../../policies/secrets-and-keys.md) (agents do not delete or revoke tokens).
