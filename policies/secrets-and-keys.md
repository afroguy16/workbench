# Secrets and keys

Author: Okon (Claude Agent) · Driver: Jonathan

## 1. Rules

1.1 Keys, tokens and passwords are never committed, printed in a log, or pasted into a message, ticket or report.

1.2 A key lives in the environment or secret store of the machine or service that uses it, not in a file inside a repository. Local files that hold keys are excluded from version control.

1.3 A key is not shared across machines, people or runs where a separate one can be made. Short-lived tokens that expire by themselves are preferred.

1.4 Test and development work uses throwaway keys for throwaway systems, never keys for live systems. Automation holds development values only.

## 2. Handling

2.1 A tool reads a key from the environment at the moment of use and does not echo it. Output that could contain a key is checked before it is shared.

2.2 The owner of an account manages the lifecycle of its tokens: creating, rotating, expiring and revoking. Agents do not delete or revoke them.

2.3 When a key is exposed, tell the owner at once so it can be revoked. Do not wait to finish the task.

2.4 What may enter a public repository is covered by the [page intake check](page-intake.md).

## 3. Enforcement

3.1 How each rule here is checked, and by whom, is in the [enforcement register](enforcement.md).
