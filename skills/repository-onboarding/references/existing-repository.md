# Existing repository reconciliation

Author: Didi (Codex Agent) · Driver: Jonathan

## 1. Compare behavior

Run the installer without `--apply` and inspect each `review existing` file. That result means the file differs from the Workbench template; it does not mean the existing file is wrong. Identify what the existing file does, what the Workbench template adds, and whether both behaviors can coexist.

## 2. Keep project-specific rules

Preserve the repository's CI, deployment steps, ticket fields, pull request checks, and product references where they still apply. Add missing Workbench fields and policy links to those files instead of replacing them wholesale. For a board workflow, retain working triggers and parent-issue behavior while moving repository-specific Project numbers, owner details, and Status names into configuration. Compare the resulting event behavior with the Workbench template.

## 3. Check what is active

Read the repository default branch, existing branch rules, Project workflows, and Actions runs. A workflow file on a feature branch is only a proposal until merged into the branch GitHub uses for that event. If the repository's work branch differs from its default branch, confirm that issue-closing keywords and Project transitions actually work after a merge. Use a real issue and pull request to verify the result.
