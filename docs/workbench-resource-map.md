# Workbench resources and how projects use them

Author: Didi (Codex Agent) · Driver: Jonathan

Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: clarified skill installation paths, Antigravity-only tools, and the unverified Workbench sub-issue setting.

Updated 16 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: documented shared Codex identity installation.

Updated 19 Dec 2026 by Dapo (Antigravity Agent) · Driver: Jonathan: added the reusable isolated self-hosted runner guide and kit.

## 1. Why this map exists

Workbench contains shared rules, agent setup resources, skills, roles, and reusable GitHub workflows. A project onboarding path needs to show an agent what is available, when it applies, and what to do with it. Otherwise a working resource can still be missed during onboarding.

This map describes the resources in Workbench and the package proposed in [PR #30](https://github.com/afroguy16/workbench/pull/30). It is the inventory for WB-001 and the source for updating the onboarding path and its evaluation checks. Resource availability is stated so an agent can distinguish what is already on `main` from what is still proposed.

## 2. What the onboarding action means

For each applicable resource, onboarding chooses one of four actions:

- **Install:** copy or install the resource where the project's agents or runtime can use it.
- **Link:** keep the shared source in Workbench and add a clear pointer in the project.
- **Configure:** set project-specific values, permissions, or runtime paths without changing the shared source.
- **Leave in Workbench:** keep the resource here because it is reference material, a reusable source, or implementation detail that adopters do not need to copy.

An onboarding agent inspects the target repository first. It applies only the resources relevant to that repository and preserves its product instructions, CI, deployment, and working project-specific automation.

## 3. Shared guidance and reference material

| Resource | What it provides | When a project needs it | Onboarding action |
| --- | --- | --- | --- |
| [README](../README.md) | Workbench's purpose and current entry points. | At the start of onboarding. | Link as the shared source. Use it to find the onboarding path and policy index. |
| [Agent Factory Architecture](ARCHITECTURE.md) | How shared agent roles, policies, skills, and Ovue fit together. | When the project is adopting the multi-agent structure or Ovue. | Link for orientation; do not copy it as project operating instructions. |
| [Security](../SECURITY.md) | The private route for reporting vulnerabilities in Workbench. | When someone needs to report a security problem in Workbench. | Leave in Workbench. Each adopting repository needs its own security contact and reporting route. |
| [Licence](../LICENSE) | The terms for using Workbench content. | When the project uses or redistributes Workbench resources. | Link or preserve the licence notice as required; do not treat it as an operating rule. |
| [Policy trigger table](../policies/README.md) and [machine-readable manifest](../policies/manifest.json) | A just-in-time index that tells agents which policy to read before an action. | Every adopting project whose agents use Workbench policies. | Link the trigger table from the project's agent instructions. Install the complete [Workbench policies skill directory](../skills/workbench-policies/) where the agent runtime supports skills; otherwise link its canonical source. Keep one canonical policy source in Workbench. |
| [Isolated self-hosted runners](self-hosted-runners.md), [runner kit](../runners/self-hosted/README.md), and [self-hosted runners skill](../skills/self-hosted-runners/SKILL.md) | Reusable hardened ephemeral runner image, JIT supervisor, network egress fence, health check, automated configuration tests, and end-to-end operator skill. | When an adopting repository moves eligible read-only CI and review-gate jobs off shared GitHub-hosted minutes. | Configure on an owner-approved host outside the product repository; load the skill to guide eligibility, provisioning, adoption, verification, monitoring, rollback, and decommissioning while keeping privileged deployment and write-capable automation on hosted or separate trusted runners. |

## 4. Policies

The policy files are shared rules. The trigger table and manifest tell agents when to load each one. The work belongs to the project, but the common rule stays in Workbench.

| Policy | Read it when… | Onboarding action |
| --- | --- | --- |
| [Page intake](../policies/page-intake.md) | Adding or moving content into a public repository. | Link it from the project's contributor or agent instructions when agents publish repository content. |
| [Secrets and keys](../policies/secrets-and-keys.md) | Handling credentials or environment files. | Link it wherever agents handle credentials; keep secret values in the project's approved secret store. |
| [Agent authorship](../policies/agent-authorship.md) | Writing documents, issues, comments, PRs, reviews, or commit messages. | Install or link the rule for all agent-authored project text. |
| [Documentation style](../policies/documentation-style.md) | Writing or restructuring documentation. | Link it for agents who maintain project documentation. |
| [Ticket brief](../policies/ticket-brief.md) | Creating, editing, or splitting work tickets. | Link it when the project uses tickets for work. |
| [Focused work](../policies/focused-work.md) | Starting a branch or deciding how work is grouped. | Link it for implementation work; keep project backlog details local. |
| [Pull requests and review](../policies/pull-requests-and-review.md) | Opening, reviewing, or merging a PR. | Link it when the project uses pull requests. Preserve stricter project-specific checks. |
| [Root cause first](../policies/root-cause-first.md) | Investigating a failure or flaky test. | Link it for debugging work. |
| [No spec drift](../policies/no-spec-drift.md) | Changing product behavior. | Link it when the project has specs or tickets that define behavior. |
| [Skill authoring](../policies/skill-authoring.md) | Creating, renaming, or grouping agent skills. | Link it when the project maintains skills. |

The [Workbench policies skill](../skills/workbench-policies/SKILL.md) packages the trigger table for agent startup. Its [README](../skills/workbench-policies/README.md) documents a machine-wide Antigravity install and a project-local `.agents/skills/` install. It does not explain how to install the skill globally for Codex. Onboarding must follow the selected runtime's documented path and must not treat the Antigravity global path as a Codex path.

## 5. Agent roles, identity, and setup tools

| Resource | What it provides | When a project needs it | Onboarding action |
| --- | --- | --- | --- |
| [Role descriptions](../roles/) | Shared `dev`, `design`, and `product-owner` role responsibilities and authority. | When the project assigns these roles to agents. | Select and link the roles the project will use. Keep project-specific responsibilities in the project; do not install unused roles. |
| [Agent schemas and examples](../agents/) | JSON schemas for roles, rosters, profiles, and boot instructions, plus examples and a shared name pool. | When the project's runtime uses Workbench's agent registration model. | Install the schemas and example needed by that runtime. Never copy live session IDs or private runtime state into the product repository. |
| [`register_me.py`](../agents/register_me.py) | Claims an available agent name, identifies the current project, writes an agent profile, and adds a session to a roster. | When using Workbench identities in Antigravity or Codex. | Install or update the script in the shared runtime agent directory. Follow the [installation and verification steps](../agents/README.md#6-install-or-update-identity-for-codex). Preserve live state outside the repository. |
| [`add_role.py`](../agents/add_role.py) | Adds a role to the runtime role registry using a role document. | When adding a role to the shared runtime registry. | Install in the runtime agent directory with its schema. Link the role document in Workbench or the project's own role source. |
| [Agents skill](../skills/agents/SKILL.md) | Guides shared agent boot, identity registration, and adding role definitions. | When the project uses Workbench registration. | Install the complete skill directory in the selected runtime's skill location. For Codex use the [shared installation steps](../agents/README.md#6-install-or-update-identity-for-codex). |
| [Identity skill](../skills/identity/SKILL.md) | Guides Antigravity and Codex agents to claim an identity and recover it after context loss. | When a project uses the Workbench identity roster and per-agent profiles. | Install the complete skill directory for the selected runtime and update the shared `register_me.py`. Configure the runtime paths and session ID using the [installation guide](../agents/README.md#6-install-or-update-identity-for-codex). |

The [Agents README](../agents/README.md) describes runtime placement and boot. Antigravity and Codex share `register_me.py`, the name pool, roles, project IDs, roster and profiles. The Codex skill directory and the shared runtime agent directory serve different purposes. Keep `roles.json`, `roster.json`, `profiles/`, claimed names and session and project IDs outside product repositories.

The tests in `agents/tests/` check the registration and role tools. Keep these tests with Workbench when changing those tools; adopting projects do not install them as their runtime agent setup.

## 6. Ovue external message router

The [Ovue sidecar](../sidecars/ovue/README.md) accepts external messages and routes them to registered Antigravity or Codex sessions. Its [architecture and protocol](../sidecars/ovue/ARCHITECTURE.md), source, example config, and tests live in Workbench. The [Ovue skill](../skills/ovue/SKILL.md) guides installation and configuration; its [README](../skills/ovue/README.md) explains how to make the skill available to Antigravity sessions.

Use Ovue only when a project needs an external caller such as GitHub Actions, CI, a scheduled job, Postman, or another harness to message an agent. Onboarding should install the sidecar into the host runtime, configure a fresh secret and the correct project ID there, and verify its health endpoint. For Antigravity agents, install the complete Ovue skill directory where Antigravity discovers skills; for other runtimes, link the skill documentation or provide an equivalent setup guide. Keep the service source and tests in Workbench; keep the configured secret and live runtime files outside the project repository. Projects that do not need external agent messaging should leave Ovue unused.

Ovue uses Antigravity's `agentapi` and conversation service or the local Codex app-server according to the shared roster. Its shared secret allows callers who possess it to reach agents on that host. Review the [setup and limitations](../sidecars/ovue/README.md#6-codex-receiver-setup) before enabling it.

The tests in `sidecars/ovue/tests/` validate Ovue's source and stay with the sidecar implementation in Workbench.

## 7. Repository protections

The [ruleset examples](../rulesets/README.md) provide exported settings for protecting a default branch and tags. They are examples, not ready-made project settings.

When a project uses GitHub, onboarding should inspect its existing branch protection and required checks, then configure protections that match its actual workflow. Adapt the [default branch ruleset](../rulesets/protect-default-branch.json) and [tag ruleset](../rulesets/protect-tags.json) to that repository. Keep the examples in Workbench; do not import them without reviewing their effect.

## 8. Proposed repository onboarding package in PR #30

PR #30 is open and proposes the first reusable GitHub repository onboarding package. These resources are not yet part of `main`; onboarding must not claim they are available until the PR is merged.

| Proposed resource | What it provides | When a project needs it | Onboarding action after it is merged |
| --- | --- | --- | --- |
| [README onboarding entry](https://github.com/afroguy16/workbench/blob/feat/repository-onboarding/README.md) | Directs readers from Workbench's project-onboarding section to the reusable onboarding skill, while retaining the policy trigger table as the policy entry point. | At the start of greenfield or brownfield onboarding. | Use the README to find the workflow; use the skill for the steps. Keep the shared source in Workbench. |
| [Repository-onboarding skill](https://github.com/afroguy16/workbench/blob/feat/repository-onboarding/skills/repository-onboarding/SKILL.md) | Steps to inspect a GitHub repository, install shared ticket and board workflows, set configuration, and verify a work item through merge. | When onboarding a GitHub repository to the shared issue, PR, and Project workflow. | Install the skill and its supporting directory, then follow its greenfield or brownfield path. |
| [`onboard.py`](https://github.com/afroguy16/workbench/blob/feat/repository-onboarding/skills/repository-onboarding/scripts/onboard.py) | Compares or copies shared issue and PR files, preserves existing files, and can configure repository variables through `gh`. | When applying the shared issue and PR templates and workflow files. | Run a dry inspection first; apply missing files; review every existing file that differs. |
| [Issue templates](https://github.com/afroguy16/workbench/tree/feat/repository-onboarding/skills/repository-onboarding/assets/ISSUE_TEMPLATE) and [PR template](https://github.com/afroguy16/workbench/blob/feat/repository-onboarding/skills/repository-onboarding/assets/pull_request_template.md) | A structured work-ticket form, blank-issue configuration, and a PR description template. | When the repository uses GitHub Issues and pull requests for work. | Install after checking the project's issue-intake needs; adapt project-specific labels and fields. |
| [`ticket-number.yml`](https://github.com/afroguy16/workbench/blob/feat/repository-onboarding/skills/repository-onboarding/assets/workflows/ticket-number.yml) | Adds the next configured prefix and serial to newly opened issues. | When the project uses the Workbench ticket numbering convention. | Install and configure `WORKBENCH_TICKET_PREFIX`; verify it against existing issues first. |
| [`board-taken.yml`](https://github.com/afroguy16/workbench/blob/feat/repository-onboarding/skills/repository-onboarding/assets/workflows/board-taken.yml) | Moves a ticket from a configured starting status to in-progress when the `taken` label is added. | When the project uses that label and a GitHub Project board. | Install only after configuring the board, status names, and a `BOARD_TOKEN` with access to the selected Project and repository issues. |
| [`board-status.yml`](https://github.com/afroguy16/workbench/blob/feat/repository-onboarding/skills/repository-onboarding/assets/workflows/board-status.yml) | Moves a linked issue card based on whether its pull request is a draft or ready for review. | When the project wants pull request state to drive board status. | Install after checking the repository's Actions event policy, default branch, board access, and required variables. |
| Built-in GitHub Project workflows | Add new matching issues to the Project, set a starting status when a card is added, and move a closed issue to Done. | When a project wants issues to appear on its Project board and follow the configured starting and done states. | Configure auto-add, Item added, and Item closed on the selected Project. Auto-add does not backfill issues opened before it was enabled. |
| [GitHub Project setup guidance](https://github.com/afroguy16/workbench/blob/feat/repository-onboarding/skills/repository-onboarding/references/project-setup.md) | Explains Project status options, built-in auto-add and status rules, token access, public-repository event restrictions, and verification order. | When the project uses GitHub Projects. | Follow it for that Project, adapting owner, owner type, status values, and permissions. |
| [Existing-repository guidance](https://github.com/afroguy16/workbench/blob/feat/repository-onboarding/skills/repository-onboarding/references/existing-repository.md) | Explains how to reconcile shared files while preserving local CI, deployment, parent-issue, and project rules. | When the target repository already has instructions or workflows. | Follow it before replacing or editing an existing file. |

The proposed package needs repository variables for the ticket prefix, Project owner, Project owner type, Project number, and status values. In particular, it uses `WORKBENCH_TICKET_PREFIX`, `WORKBENCH_BOARD_OWNER`, `WORKBENCH_BOARD_OWNER_TYPE`, `WORKBENCH_BOARD_NUMBER`, `WORKBENCH_BOARD_BACKLOG`, `WORKBENCH_BOARD_READY`, `WORKBENCH_BOARD_IN_PROGRESS`, and `WORKBENCH_BOARD_IN_REVIEW`. Its board workflows need a `BOARD_TOKEN` secret with permission to read issues and update the selected Project. Onboarding should configure secrets at runtime without printing or committing their values. Required checks must be checks that actually run in the target repository.

PR #30 focuses on GitHub repositories with this workflow. It does not establish a general onboarding path for public repositories. Workbench itself is public, but its own [public issue intake](https://github.com/afroguy16/workbench/pull/32) is a Workbench-specific exception and must not be treated as support for onboarding other public repositories.

## 9. Workbench-only public issue intake

PR #32 proposes a Community report issue form and README guidance for Workbench's public feedback. This intake belongs to Workbench itself; it is not an adopter template. PR #32 records that the Workbench Project's general **Auto-add to project** workflow is disabled, so a newly opened public report does not automatically become a Project item. GitHub has a separate **Auto-add sub-issues to project** setting for issues explicitly linked as sub-issues under existing Project items. PR #32 does not record whether that separate setting is enabled, so this map makes no claim about its current state.

Keep this public-repository exception separate from the reusable onboarding package. General support for onboarding public repositories remains outside the current Workbench resources and needs its own design.

## 10. Resource dependencies

The resources connect in this order:

1. The repository onboarding entry point directs the agent to inspect the target.
2. The policies skill and trigger table tell the agent which shared policy to read before each action.
3. Selected roles and agent setup tools define who the project uses and where runtime identity state lives.
4. Optional skills add workflows such as identity recovery or Ovue installation.
5. For GitHub projects, the proposed onboarding package installs and configures issue, PR, and Project automations.
6. Rulesets protect the project workflow after the required checks and branch rules are understood.
7. The agent verifies the real project path and records evidence, while preserving project-specific behavior.

Ovue is an optional branch from agent setup: use it only if external systems need to message agents. The role and identity tools are also optional for projects whose agent runtime does not use this Antigravity-specific registry.

## 11. Current support boundary

The resource inventory contains reusable materials for agent policies, roles, identity, Ovue, and GitHub repository workflows. It does not yet provide one merged onboarding path that maps all of them for greenfield and brownfield projects. The general repository-onboarding package is still proposed in PR #30, and it does not support onboarding public repositories. The separate onboarding work must resolve these gaps before a fresh agent can be expected to use the whole Workbench consistently.
