---
name: repository-onboarding
description: Configure or audit a GitHub repository's complete Workbench ticket, pull request, Project, and protection automation as one package.
---

# Repository onboarding

Author: Didi (Codex Agent) · Driver: Jonathan
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: documented the signed-in browser fallback when CLI access is unavailable.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: aligned onboarding instructions with the all-or-nothing lifecycle contract.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: clarified the driver-authorization path when the driver authored the pull request.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: added the configured ticket integration branch and Ready status owner.

## 1. Inspect

Read the Workbench policy trigger table and the repository's agent and contributor instructions. Install the entire repository-onboarding skill directory so its templates, reference guides, and installer are available. Inspect the target repository's issue and pull request templates, workflows, Project, branch rules, required checks, Actions policies, and existing credentials. Identify current behavior and conflicts. Keep application-specific CI and deployment steps in the target repository.

## 2. Configure

Follow [GitHub Project setup](references/project-setup.md) for the canonical contract and [existing repository reconciliation](references/existing-repository.md) when onboarding an existing repository.

Adoption is all-or-nothing. Install the entire package and configure every required setting. The only installer inputs that vary are the ticket prefix, ticket integration branch, Project owner login, owner type (`user` or `organization`), and Project number. Status names and intake behavior are fixed by the contract. The required credential is the repository Actions secret whose name is derived from the repository name as described in GitHub Project setup; never put its value in a file or response.

Create a local JSON configuration with `ticket_prefix`, `integration_branch`, `board_owner`, `board_owner_type`, and `board_number`. Run `python3 <installed-skill-dir>/scripts/onboard.py <repo> --config <config.json>` to inspect. Add `--apply` to copy missing files. Add `--set-variables` only when the existing `gh` login can administer repository variables; otherwise set them in the owner's signed-in browser. Do not request or create a broad account-level CLI credential for setup. The installer never overwrites existing files; reconcile every `review existing` result to the complete package. Configure the required Project credential, branch protection, Actions policy, and merged-branch deletion through the available GitHub interface. Install all files through a reviewed pull request into the default branch before smoke testing.

## 3. Verify

Follow the complete verification checklist in [GitHub Project setup](references/project-setup.md). Confirm the full issue-to-merge lifecycle, CI, branch deletion, and no duplicate Project automations. Record evidence for every step. A local file-copy check is only a preflight; adoption passes only after live GitHub events and Project transitions are observed.
