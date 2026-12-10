---
name: repository-onboarding
description: Bring a new or existing repository through all applicable Workbench resources and GitHub work automations; use when asked to set up or audit a project's Workbench onboarding.
---

# Repository onboarding

Author: Didi (Codex Agent) · Driver: Jonathan

Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: expanded onboarding to cover the resource map, runtime limits, and separate greenfield and brownfield paths.

Use this skill to bring a repository into the applicable Workbench workflow. Keep the project's product rules, tests, deployment steps, and working automation in that project.

## 1. Scope and decisions

### 1.1 Check support

This skill's reusable issue, pull request, and Project automations are for GitHub. It does not provide public-repository onboarding. Workbench's own public issue form is specific to Workbench; do not use it as evidence that public-repository onboarding is supported.

Shared resources can still apply when a project uses another agent runtime. Only install a skill or runtime tool where that runtime documents a supported location and use. If no compatible installation is documented, link the Workbench source and report the gap. Do not say a resource is installed when it is only linked.

### 1.2 Choose an action for each resource

Read the [Workbench resource map](https://github.com/afroguy16/workbench/blob/main/docs/workbench-resource-map.md). Consider every item that applies to this project, then record one action and a short reason:

- **Install:** put the complete required files or skill directory where the project or agent runtime can use them.
- **Link:** point the project's agent instructions to the canonical Workbench source.
- **Configure:** set project-specific values or permissions in the project's approved settings.
- **Leave in Workbench:** keep shared source, tests, examples, or an unused optional resource here.

Do not copy a shared policy into the project and create a second source that can drift. Link the policy and install its skill directory only where the runtime supports it.

## 2. Inspect before changing anything

Read the Workbench [policy trigger table](../../policies/README.md) and load the policies that apply to the work. Inspect the target repository's instructions, product documents, issue and pull request templates, workflows, tests, Project board, branch rules, and existing credentials. Identify the agent runtime and the project's source control and work-tracking tools.

Classify the target as greenfield or brownfield. For a brownfield project, record what currently works before proposing changes. For a greenfield project, identify the choices the owner must make, such as roles, work tracker, and whether external systems need to message agents.

## 3. Apply the relevant Workbench resources

Use the resource map to decide which rows apply. These are the main resource families and their boundaries:

| Resource family | When it applies | What to do |
| --- | --- | --- |
| Policies and policy skill | Every project whose agents follow Workbench policies. | Add a policy pointer to the project's agent instructions. Install the complete [policy skill directory](../workbench-policies/) where the runtime supports it; otherwise link the source. Keep policy text canonical in Workbench. |
| Shared guidance and supporting pages | During onboarding and when the topic applies. | Use the README and resource map as entry points. Link Workbench's architecture, security, or license page when relevant; keep the target project's own product and security details in that repository. Preserve applicable license notices. |
| Roles | When the project assigns Workbench roles to agents. | Select only the needed descriptions from [Workbench roles](../../roles/) and link them. Keep project-specific responsibilities in the project. |
| Agent schemas and registration tools | When the agent runtime uses Workbench's registration model. | Use the schemas and examples in [agents](../../agents/) as needed. `register_me.py`, `add_role.py`, and the [Agents](../agents/SKILL.md) and [Identity](../identity/SKILL.md) procedures are for Antigravity. Install them only in that runtime. Other runtimes may use role descriptions and schemas as reference material, but copying these scripts does not make them compatible. Keep profiles and rosters outside the product repository. |
| Ovue | When an external system needs to message Antigravity agents. | Install the complete [Ovue skill directory](../ovue/) and the [sidecar](../../sidecars/ovue/) in the Antigravity runtime. Follow the skill to configure its secret and project, then verify it. Leave Ovue unused when the project does not need external agent messaging. |
| GitHub issue and pull request files | When the project uses GitHub issues and pull requests. | Use the complete repository-onboarding skill directory, including its `assets/` and `scripts/`. Follow section 3.1 to inspect files, install missing files, and optionally set repository variables. |
| GitHub Project automations | When the project uses GitHub Projects. | Create or select the Project, configure its Status options and built-in workflows, then set the required repository variables and `BOARD_TOKEN` secret. Use the [Project setup guide](references/project-setup.md). Never put secret values in files or responses. |
| Rulesets and checks | When the project uses GitHub branch or tag protections. | Adapt Workbench's [ruleset examples](../../rulesets/README.md) after identifying checks that actually run. Preserve existing protections that are stronger or project-specific. |
| Workbench tests, examples, and implementation source | When maintaining the shared Workbench resource itself. | Leave these in Workbench. Do not copy tests or server source into an adopting product repository unless that project has a separate reason to own them. |

### 3.1 Install GitHub issue and pull request files

The installer copies issue templates, the pull request template, and three workflows. It does not install roles, policies, skills, Ovue, or rulesets. Apply those separately only when the resource map says they fit the project.

Create a local JSON configuration with `ticket_prefix`, `board_owner`, `board_owner_type`, `board_number`, `backlog`, `ready`, `in_progress`, and `in_review`. Use the real values from the target repository and Project. Never put credentials in this JSON file.

First inspect the target without changing it:

`python3 <installed-skill-dir>/scripts/onboard.py <target-repo> --config <config.json>`

Review each result. A `review existing` result means the file differs from the template; inspect its behavior before deciding what to change. To copy missing files, run the same command with `--apply`. Add `--set-variables` only when the available `gh` login can administer variables in the target repository. Configure `BOARD_TOKEN` separately as a repository secret, following the [Project setup guide](references/project-setup.md).

## 4. Greenfield path

1. Confirm the repository's visibility, agent runtime, and work tracker. Public-repository onboarding is unsupported.
2. Use the resource map to choose the roles, policies, skills, and optional runtime tools the project needs.
3. Add a short pointer to Workbench policies in the project's agent instructions. Write project-specific product, test, deployment, and operating instructions in the repository.
4. If using GitHub issues and Projects, create or select the Project and confirm its Status options. Prepare the required configuration, then follow section 3.1 to inspect the proposed issue and pull request files. Review the output before applying missing files.
5. Configure the Project variables, `BOARD_TOKEN`, built-in workflows, required checks, and branch rules. Use the actual Project owner, owner type, number, and Status values. Do not use example values in a real project.
6. Submit the setup through a pull request to the default branch. Workflows that listen for repository events must be on the branch GitHub uses for those events before they can be verified.

## 5. Brownfield path

1. Read the current agent instructions and record the working issue, pull request, CI, deployment, Project, and branch-protection behavior.
2. Compare each applicable Workbench resource with what the project already has. Identify which behavior is missing and which local behavior must remain.
3. Follow section 3.1 to inspect proposed files. Review every `review existing` result. Add missing behavior to existing files where possible; do not replace a working local file just because it differs from a Workbench template.
4. Configure only missing Project settings, variables, and secrets. Preserve existing labels, Status names, workflow triggers, and parent-issue behavior unless an agreed change requires otherwise.
5. Submit the changes through a pull request. Confirm the existing project workflow still works after the changes reach the default branch.

For detailed file reconciliation, use [existing-repository guidance](references/existing-repository.md). For board setup and permissions, use the [Project setup guide](references/project-setup.md).

## 6. Verify and hand off

Verify each selected resource after it has been applied. For a GitHub issue and Project workflow, merge the setup pull request first, then create one small smoke issue. Confirm its ticket number and board card, add the `taken` label, and check the In progress transition. Open a linked draft pull request, check its In progress state, mark it ready and check In review, then merge and confirm the issue closes and reaches Done. Capture links to the issue, Project item, workflow runs, and pull request as evidence.

This smoke check verifies setup in the target repository. It is not the blind onboarding evaluation used to judge whether Workbench's onboarding covers the full workflow.

Record the greenfield or brownfield path, agent runtime, each resource action and reason, settings applied, verification evidence, and any blocked or unsupported item with the exact owner action needed. Do not report a step as passed unless its result was observed.

## 7. Stop and report

- If a required permission or setting is unavailable, report the exact action the repository owner needs to take. Do not guess or silently skip it.
- If existing behavior conflicts with a Workbench template, explain the difference and preserve the working project behavior until the owner decides how to resolve it.
- If the target is public or its runtime cannot use a required skill or tool, state that the current onboarding path does not support that case. Do not claim success by copying unrelated files.
