# workbench

Shared roles, policies and workflows for running projects with AI agents. Written at a high level so any project can reuse them. See [the agent factory architecture](docs/ARCHITECTURE.md) for how the parts fit together.

This repository is being set up. Content arrives one reviewed pull request at a time.

Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: added the project onboarding path.
Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: linked the reusable repository onboarding skill.
Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: connected onboarding to the resource map and clarified greenfield and brownfield paths.

## 1. Contributions

1.1 This repository is offered as it is. There is no support and no promise of replies.

1.2 Issues are switched off, and pull requests from outside are not accepted. Fork it and adapt it to your own projects.

1.3 To report a security problem, follow the steps on the security page, not an issue or a pull request.

## 2. Bring Workbench into a project

Use the [repository onboarding skill](skills/repository-onboarding/SKILL.md) as the procedure for a new or existing project. It guides the agent through all applicable Workbench resources and distinguishes what to install, link, configure, or leave here. Use the [resource map](https://github.com/afroguy16/workbench/blob/main/docs/workbench-resource-map.md) as the inventory and the [policy trigger table](policies/README.md) to find which shared policy applies to each action.

The reusable repository and Project automations in this path are for GitHub. Public-repository onboarding is not supported. Workbench's own public issue form is a Workbench-specific exception and is not a pattern for other projects.

### 2.1 New project

Follow the skill's greenfield path. Choose only the roles and optional tools the project needs. Add a Workbench policy pointer to the project's agent instructions, and keep product, test, deployment, and operating details in that project.

### 2.2 Existing project

Follow the skill's brownfield path. Inspect the project's current instructions, workflows, checks, rules, and board before changing anything. Add missing Workbench practices while preserving project-specific behavior that still applies.

### 2.3 Finish onboarding

Follow the skill's verification steps and record what was installed, linked, configured, or left in Workbench. A smoke issue and pull request confirm the target project's setup; they are not the separate blind evaluation of Workbench onboarding.

## 3. Licence

Licensed under the MIT licence (see LICENSE).
