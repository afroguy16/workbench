# Isolated self-hosted Actions runner kit

Author: Dapo (Antigravity Agent) · Driver: Jonathan

This directory contains the reusable configuration, hardened container image, firewall fence, JIT supervisor, health check, systemd unit, and automated tests for running repo-restricted GitHub Actions jobs in disposable containers.

Read [the self-hosted runners guide](../../docs/self-hosted-runners.md) for the full threat model, eligible job policy, provisioning steps, monitoring, and rollback procedure.

## 1. Files

- `Dockerfile` and `entrypoint.sh`: Non-root, ephemeral, multi-arch (`amd64` / `arm64`) GitHub Actions runner image with pinned runner checksum verification.
- `runner.env.example`: Placeholder configuration file documenting every supported environment variable and default resource cap for the isolated PR runner (`<repo>-isolated`).
- `deploy.runner.env.example`: Separate placeholder configuration for a locked-down dev/staging deploy runner (`<repo>-deploy`) using a distinct network, token file, container, and ephemeral volume.
- `break_glass_routing.py`: Repo-agnostic Python 3 stdlib break-glass routing and dispatch policy engine (`BreakGlassRoutingEngine`, `GitHubActionsRoutingClient`, `WorkflowPolicySpec`).
- `runner_supervisor.py`: Host-side Python 3 stdlib supervisor that enforces disk headroom, mints single-use GitHub JIT runner configs, and launches hardened `--rm` containers without passing secrets on the command line.
- `egress-fence.sh`: Idempotent `iptables` script that creates an isolated Docker bridge and blocks container access to the host interface, loopback, link-local, and RFC 1918 private networks while allowing outbound DNS and HTTPS (`443/tcp`).
- `healthcheck.py`: Deterministic JSON health check for host monitoring and availability checks.
- `gha-runner@.service`: Hardened `systemd` template unit for running one supervised runner slot per repository config file.
- `tests/test_runner_config.py`: Automated unit tests covering config validation, hardened container arguments, disk circuit breaker, firewall rules, redaction, and template hygiene.

## 2. Running automated checks

```bash
python3 -m unittest discover -s runners/self-hosted/tests -v
```
