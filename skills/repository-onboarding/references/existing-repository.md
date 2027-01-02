# Existing repository reconciliation

Author: Didi (Codex Agent) · Driver: Jonathan
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require full canonical adoption while preserving product-specific workflows.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: align review evidence with explicit driver merge authorization.
Updated 12 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: require inspection of the configured ticket integration branch.

## 1. Inspect before changing

Run the installer without `--apply`. A `review existing` result means the file differs from the canonical template and requires review. Inspect its actual behavior, current Project automations, branch rules, Actions policy, and recent runs. Keep product CI, deployment, and product-specific instructions.

## 2. Reconcile to the whole standard

Adoption is all-or-nothing. Bring every issue, pull request, Project, credential, protection, and branch-deletion behavior into the canonical contract in [GitHub Project setup](project-setup.md). Do not preserve conflicting board behavior, customize the status names, or install only selected workflows. Preserve unrelated product CI and combine files only where their triggers and permissions remain clear and safe. Never replace a working product workflow without reviewing its contents and explaining the migration.

If the repository cannot meet a required behavior, including the driver's explicit merge authorization, mark adoption incomplete and identify the specific owner action. Do not report a partial setup as adopted.

## 3. Confirm the live configuration

Check the default and configured ticket integration branches, exact Project Status options, all Project built-ins, Actions permission and event policies, secret presence without reading its value, required checks, the driver approval gate (native review where supported or explicit PR approval where not), and merged-branch deletion. Check successful workflow runs and current Project states. Feature-branch files are proposals until merged into the default branch. Smoke-test only after the complete setup reaches that branch.
