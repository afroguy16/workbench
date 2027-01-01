# workbench

Shared roles, policies and workflows for running projects with AI agents. Written at a high level so any project can reuse them. See [the agent factory architecture](docs/ARCHITECTURE.md) for how the parts fit together.

This repository is being set up. Content arrives one reviewed pull request at a time.

Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: added the project onboarding path.
Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: enabled structured public issue intake while keeping community reports off the internal work board.
Updated 26 Dec 2026 by Tolu (Codex Agent) · Driver: Jonathan: clarified Workbench-only intake remains separate from public-repository onboarding.

## 1. Contributions

1.1 This repository is offered as it is. There is no support and no promise of replies.

1.2 Public issues are open for bug reports, questions, and suggestions. Use the Community report form and do not include sensitive information. Pull requests from outside are not accepted; fork the repository and adapt it to your own projects.

1.3 To report a security problem, follow the steps on the security page, not a public issue or pull request.

1.4 Community reports are public input, not accepted work. This Workbench-only intake is not public-repository onboarding. Maintainers triage reports before adding planned work to the internal Project. The Workbench Project does not automatically add repository issues.

## 2. Bring Workbench into a project

Workbench owns shared roles, policies, skills and review rules. A project keeps its own product specification, deployment facts and operating instructions. Start with the [policy trigger table](policies/README.md); read each policy when its work is about to happen.

### 2.1 New project

Choose the roles that will do the work and give the project a short pointer to Workbench in its agent and contributor instructions. Write the project's own product and operating documents in its repository. Set up a place for tickets, a pull request path, automated checks and branch protection using the linked Workbench policies.

### 2.2 Existing project

Inspect the project's current instructions, tickets, branches, checks and release path. Compare its shared work rules with Workbench and resolve conflicts before changing them. Replace duplicated shared rules with links to Workbench. Keep project-specific product, test and deployment information in the project.

### 2.3 Verify the workflow

Create one small, real work item in the project's chosen tracker. Take it through a focused branch, linked draft pull request, automated checks, review and merge. Confirm that branch protection and the project's work board behaved as intended. Use the verified path for later work.

## 3. Licence

Licensed under the MIT licence (see LICENSE).
