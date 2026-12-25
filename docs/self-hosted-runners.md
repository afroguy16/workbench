# Reusable isolated self-hosted Actions runners

Author: Dapo (Antigravity Agent) · Driver: Jonathan

## 1. Purpose

Repeated pull request checks and review gates consume shared GitHub-hosted Actions minutes. This guide defines a reusable, isolated, repository-restricted self-hosted runner setup that shifts eligible read-only jobs onto an owner-approved host while keeping Workbench checks, required check names, and security boundaries intact.

The companion configuration, container build, firewall script, supervisor, and automated tests live in [the self-hosted runner kit](../runners/self-hosted/README.md). Agents executing this workflow end to end can load [the self-hosted runners skill](../skills/self-hosted-runners/SKILL.md).

## 2. Isolation model and safe job policy

### 2.1 Execution boundary

Every job executes inside a fresh, disposable container created for that single job and destroyed immediately on exit:

1. A host-side supervisor holds the repository-scoped runner registration credential in a host-only root-readable file outside every container and repository (see [secrets and keys](../policies/secrets-and-keys.md)).
2. Before launching a slot, the supervisor requests a single-use, auto-ephemeral just-in-time (JIT) runner configuration from GitHub's REST API (`POST /repos/{owner}/{repo}/actions/runners/generate-jitconfig`), explicitly merging `self-hosted`, `linux`, and `<arch>` with the repository-specific labels (GitHub's JIT endpoint does not auto-populate default OS/arch labels).
3. The container receives only the single-use JIT configuration through its process environment (`docker run -e ENCODED_JIT_CONFIG`), never via command-line arguments and never with a reusable registration token or personal access token. The entrypoint forwards it through `ACTIONS_RUNNER_INPUT_JITCONFIG`, unsets `ENCODED_JIT_CONFIG`, and invokes `Runner.Listener run` with no `--jitconfig` command-line argument; `Runner.Listener` removes `ACTIONS_RUNNER_INPUT_JITCONFIG` from its environment before spawning job worker processes (the single-use JIT payload is consumed at listener startup and never passed to job steps).
4. The container runs as an unprivileged user (`10001:10001`) with `--rm`, `--read-only`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, no host bind mounts, and no Docker socket access.
5. Writable scratch stays strictly ephemeral: `/runner` (including `/runner/_work` and diagnostics) uses a newly created per-job Docker volume destroyed immediately on container exit (keeping build artifacts off container RAM under cgroup v2 `tmpfs` accounting while keeping the container OS root filesystem strictly `--read-only`), and small runtime directories (`/tmp` and `/home/runner`) use size-bounded `tmpfs` mounts.
6. A dedicated bridge network (`enable_icc=false`) and host firewall fence (`runners/self-hosted/egress-fence.sh`) enforce both `DOCKER-USER` (forward) and `INPUT` (host-bound) rules so containers can reach only outbound DNS and HTTPS (`443/tcp`) on public addresses while blocking traffic to the host interface, loopback, link-local, carrier-grade NAT, and RFC 1918 private networks.
7. When a slot stops cleanly while idle or exits with an error before completing a job, the supervisor removes the orphaned container, ephemeral volume, and GitHub runner registration automatically so stale offline runners do not accumulate.

### 2.2 Eligible and excluded jobs

Do not mix untrusted pull request code execution with privileged deployment or write-capable token workflows on the same runner pool.

| Workflow or job class | Examples | Run on isolated PR runner | Reason |
| --- | --- | --- | --- |
| Read-only pull request CI | Unit tests, linters, type checks, application builds with `contents: read` | Yes (private repos or trusted non-fork triggers) | High minute usage; no deployment or write secrets. |
| Read-only review gates | `Review evidence gate`, `PR description gate`, `Review status gate`, reviewer tool unit tests | Yes | Frequent re-runs on pull request updates and review refreshes; read-only token scope. |
| Deployment workflows (production) | Production deploy triggers holding prod deploy tokens | No (keep GitHub-hosted) | Production credentials must remain on GitHub-hosted runners. |
| Trusted dev/staging deploy workflows | Dev/staging deploy triggers (`push` to `dev` or manual `workflow_dispatch` on `dev` only) | Separate locked-down `<repo>-deploy` runner (only when `BREAK_GLASS_RUNNER_ENABLED == 'true'`) | Must never share a container, volume, network, or registration token with `<repo>-isolated`; never triggered by `pull_request` or untrusted code. |
| Privileged or write-capable automation | `pull_request_target`, project board sync with PATs, `actions: write`, `issues: write`, `contents: write` | No (keep hosted or separate trusted runner) | Separates write credentials from untrusted branch code and preserves repo automation if the runner host is offline. |
| Public repository fork pull requests | Untrusted external fork PRs | No | Self-hosted runners must not execute unreviewed code from arbitrary public forks. |

## 3. Provisioning and registration

### 3.1 Host requirements

Prepare an owner-approved Linux host or VM with Docker, `systemd`, `iptables`, Python 3.11 or newer, and cgroup v2 memory and CPU enforcement enabled. Confirm the host has enough spare CPU, RAM, and disk headroom for both the runner image (~0.9 GiB) and active job scratch space without starving other services on the host.

### 3.2 Repository-scoped credential

Create a repository-restricted credential scoped only to the single adopting repository with **Administration: Read and write** (fine-grained PAT or a dedicated GitHub App installation token broker). Do not grant organization-wide, multi-repository, or write-code permissions.

Store the token on the host in a root-only file (`0600 root:root`), for example `/etc/gha-runner/<repo>.token`, and reference its path via `GITHUB_TOKEN_FILE` in `/etc/gha-runner/<repo>.env` (`0600 root:root`). Never commit credentials, print them in logs, or mount them into containers.

### 3.3 Runner labels and resource limits

Use deterministic labels so workflows target only the isolated runner registered for that repository:

- Standard labels: `self-hosted`, `linux`, `<arch>` (`arm64` or `x64`), and `<repo>-isolated`.
- Default conservative limits for a shared or small host (override in `/etc/gha-runner/<repo>.env` per host capacity):
  - `CONCURRENCY`: `1` ephemeral container slot per host instance.
  - `CPU_LIMIT`: `1.0` vCPU.
  - `MEMORY_LIMIT`: `1280m` (`MEMORY_SWAP_LIMIT=1536m`).
  - `PIDS_LIMIT`: `256`.
  - `TMPFS_TMP_SIZE`: `128m` and `TMPFS_HOME_SIZE`: `64m` (`/runner` uses a per-job ephemeral Docker volume deleted on exit).
  - `MIN_FREE_DISK_MIB`: `3072` (supervisor refuses to spawn a slot if host free disk drops below this floor).
  - `JOB_TIMEOUT_SECONDS`: `1800`.

### 3.4 Build and install

1. Create the host-only installation and configuration directories and install the runner kit scripts and systemd template with root ownership:
   ```bash
   install -d -m 0755 -o root -g root /opt/workbench-runner
   install -d -m 0700 -o root -g root /etc/gha-runner
   install -m 0755 -o root -g root runners/self-hosted/runner_supervisor.py /opt/workbench-runner/runner_supervisor.py
   install -m 0755 -o root -g root runners/self-hosted/healthcheck.py /opt/workbench-runner/healthcheck.py
   install -m 0755 -o root -g root runners/self-hosted/egress-fence.sh /opt/workbench-runner/egress-fence.sh
   install -m 0644 -o root -g root runners/self-hosted/gha-runner@.service /etc/systemd/system/gha-runner@.service
   ```
2. Build the runner image from [the Dockerfile](../runners/self-hosted/Dockerfile) for the host architecture (`linux/arm64` or `linux/amd64`):
   ```bash
   docker build --build-arg TARGETARCH=arm64 -t workbench-gha-runner:latest runners/self-hosted
   ```
3. Copy [the example environment file](../runners/self-hosted/runner.env.example) to `/etc/gha-runner/<repo>.env` (`0600 root:root`) and fill in `REPO_OWNER`, `REPO_NAME`, `RUNNER_ARCH`, `RUNNER_LABELS`, resource limits, and `GITHUB_TOKEN_FILE`. Have the repository owner place the single-repository credential in `GITHUB_TOKEN_FILE` (`0600 root:root`).
4. Validate the configuration without contacting GitHub:
   ```bash
   python3 /opt/workbench-runner/runner_supervisor.py --env-file /etc/gha-runner/<repo>.env --check-config
   ```
5. Create the isolated Docker bridge network and apply the egress fence:
   ```bash
   /opt/workbench-runner/egress-fence.sh apply --network gha_runner_net --subnet 172.30.0.0/24
   ```
6. Reload systemd and start `/etc/systemd/system/gha-runner@.service`:
   ```bash
   systemctl daemon-reload
   systemctl enable --now gha-runner@<repo>.service
   ```

### 3.5 Cleanup and decommissioning

To remove a runner cleanly:

1. Stop and disable the unit: `systemctl disable --now gha-runner@<repo>.service`.
2. Verify no runner container or ephemeral volume remains (`docker ps -a --filter label=workbench.runner.repo=<owner>/<repo>` and `docker volume ls --filter label=workbench.runner.repo=<owner>/<repo>`).
3. Remove the egress fence rules and isolated bridge if no other runner uses them: `/opt/workbench-runner/egress-fence.sh remove --network gha_runner_net --subnet 172.30.0.0/24`.
4. Confirm the repository's GitHub Settings -> Actions -> Runners page shows no active stale runner (ephemeral JIT runners deregister automatically on clean exit; remove any offline entry left by a hard kill).
5. Ask the account or credential owner to revoke the repository-scoped token in GitHub settings and remove `/etc/gha-runner/<repo>.token` and `/etc/gha-runner/<repo>.env` (per [secrets and keys](../policies/secrets-and-keys.md), agents do not delete or revoke tokens).

### 3.6 Separate locked-down dev/staging deploy runner (`<repo>-deploy`)

When a repository adopts a break-glass dev/staging deploy runner (`self-hosted,linux,<arch>,<repo>-deploy`):

1. **Strict isolation from `<repo>-isolated`:** Provision it from `runners/self-hosted/deploy.runner.env.example` as a separate systemd unit (`gha-runner@<repo>-deploy.service`) with its own root-only token file (`/etc/gha-runner/<repo>-deploy.token`, `0600 root:root`), its own Docker bridge (`gha_deploy_net`, e.g., `172.31.0.0/24`), its own ephemeral container, and its own per-job ephemeral workspace volume. Never share registration credentials, containers, or volumes with `<repo>-isolated`.
2. **Hosted default & break-glass toggle:** Keep `ubuntu-latest` as the default when `vars.BREAK_GLASS_RUNNER_ENABLED != 'true'`. Only route to `["self-hosted","linux","<arch>","<repo>-deploy"]` when `BREAK_GLASS_RUNNER_ENABLED == 'true'`.
3. **Trusted branch triggers only:** Restrict the workflow with `if: (github.event_name == 'push' && github.ref == 'refs/heads/dev') || (github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/dev')`. Never allow `pull_request`, `pull_request_target`, or untrusted code, and keep production deployment workflows (`Deploy Prod`) on GitHub-hosted runners.
4. **Reusable routing engine:** Downstream Ops dashboards should consume `runners/self-hosted/break_glass_routing.py` (`BreakGlassRoutingEngine`) rather than re-implementing GitHub trust/sync policy.

## 4. Adopting in a repository

### 4.1 Workflow configuration

Update only eligible read-only jobs (section 2.2) to select the isolated runner labels while preserving exact workflow names, job names, triggers, permissions, and checkout refs.

To make rollback instant without a workflow diff, a repository may optionally gate `runs-on` through a repository variable (for example `vars.ISOLATED_RUNNER_ENABLED == 'true'`) that switches cleanly between the isolated runner label array and `ubuntu-latest`:

```yaml
runs-on: ${{ vars.ISOLATED_RUNNER_ENABLED == 'true' && fromJSON('["self-hosted","linux","arm64","repo-isolated"]') || 'ubuntu-latest' }}
```

Keep required check names unchanged so branch protection, rulesets, and [the review refresh workflow](reviewer-app.md#6-refresh-original-gate-runs) match the exact same check names before and after adoption.

### 4.2 Verification checklist

Before keeping a repository on the runner, verify all four behaviors on a disposable pull request:

1. **Passing CI and review checks:** Eligible jobs execute on the registered self-hosted runner and report green under the exact required check names.
2. **Failing CI case:** Introduce a deliberate failing test or lint error; confirm the job runs on the self-hosted runner and reports red.
3. **Failing and refreshed review gate case:** Confirm `Review status gate` and `Review evidence gate` fail when required approval or evidence is missing, then rerun and pass on the current head after valid review and evidence are submitted (see [reviewer app verification](reviewer-app.md#4-verify)).
4. **Excluded workflows unchanged:** Confirm deployment and privileged write workflows remain on GitHub-hosted runners.

## 5. Monitoring, failure recovery, and rollback

### 5.1 Availability monitoring

Run `runners/self-hosted/healthcheck.py --env-file /etc/gha-runner/<repo>.env` on a timer or from host monitoring. The check outputs deterministic JSON reporting:

- Disk headroom against `MIN_FREE_DISK_MIB`.
- Active container state and uptime.
- Optional systemd unit active state (`--service gha-runner@<repo>.service`).
- Optional GitHub runner registration status (`--check-github`, requiring `online_count >= 1` for healthy status) without echoing credentials.

### 5.2 Concurrency and backpressure

Each supervisor instance runs one ephemeral container at a time (`concurrency = 1`). When a pull request triggers multiple eligible jobs simultaneously, GitHub queues subsequent jobs until the current container finishes, self-destructs, and the supervisor launches the next fresh container. If host free disk falls below `MIN_FREE_DISK_MIB`, the supervisor pauses new launches and logs a circuit-breaker alert rather than risking host disk exhaustion.

### 5.3 Failure recovery

- **Container exited non-zero or OOM-killed:** Inspect `journalctl -u gha-runner@<repo>.service -n 100`. Because containers are ephemeral, no corrupted workspace persists; adjust `MEMORY_LIMIT` or keep memory-heavy jobs on hosted runners if OOM repeats.
- **JIT token minting fails (HTTP 401/403/404):** Verify token expiry and `Administration: Read and write` scope on the target repository, replace the host token file (`0600 root:root`), and restart the unit.
- **Host reboot or firewall drift:** `ExecStartPre` reapplies `egress-fence.sh apply` before each supervisor start so network isolation is restored automatically.
- **Stuck job beyond timeout:** The supervisor terminates the container after `JOB_TIMEOUT_SECONDS`, removes it, and logs the timeout so the queue recovers automatically.

### 5.4 Rollback to GitHub-hosted runners

Test rollback during pilot adoption and follow the same steps during an incident:

1. If using the repository variable toggle (section 4.1), set `ISOLATED_RUNNER_ENABLED` to `false` (or revert the workflow `runs-on:` commit back to `ubuntu-latest`).
2. Stop the host supervisor: `systemctl stop gha-runner@<repo>.service`.
3. Trigger or rerun a pull request check and confirm the job runs on a GitHub-hosted runner (`ubuntu-latest`) with all required check names intact.

## 6. Measuring before and after usage

Record a baseline before switching any job and compare it against post-adoption runs using these separate fields:

| Metric | What to record |
| --- | --- |
| Eligible jobs moved | Exact workflow and job names switched to the isolated runner. |
| Excluded jobs retained on hosted | Exact workflow and job names kept on GitHub-hosted runners and why. |
| Before: GitHub-hosted minutes | Billed hosted minutes per PR cycle (note that GitHub rounds each hosted job up to a whole minute) and sample window total. |
| After: Self-hosted execution | Self-hosted job count, wall-clock duration per job, and 0 GitHub-hosted minutes consumed for moved jobs. |
| Remaining hosted usage | Hosted minutes still consumed by excluded workflows and remaining monthly plan allowance (reported separately from runner capacity). |
| Runner host capacity | Host vCPU, RAM, disk headroom, configured container caps, concurrency (`1`), and measured peak CPU/RAM/disk during the heaviest job. |

## 7. Automated configuration checks

Workbench runs `runners/self-hosted/tests/test_runner_config.py` in CI via `.github/workflows/self-hosted-runner-tests.yml` whenever runner kit files or this guide change. The suite verifies configuration schema validation, hardened Docker execution flags (no Docker socket, no root user, no CLI secret leakage, read-only rootfs, dropped capabilities), disk-floor circuit breaking, egress firewall rule generation, health check output redaction, and Dockerfile/example hygiene.
