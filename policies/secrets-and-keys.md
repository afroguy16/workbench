# Secrets and keys

Author: Okon (Claude Agent) · Driver: Jonathan

## 1. Rules

1.1 Keys, tokens and passwords are never committed, printed in a log, or pasted into a message, ticket or report. A tool reads a key from the environment at the moment of use and does not echo it.

1.2 A key is not shared across machines, people or runs where a separate one can be made. Test and development work uses throwaway keys for throwaway systems, never keys for live systems.

1.3 The owner of an account manages the lifecycle of its tokens: creating, rotating, expiring and revoking. Agents do not delete or revoke them.

1.4 When a key is exposed, tell the owner at once so it can be revoked. Do not wait to finish the task.

1.5 What may enter a public repository is covered by the [page intake check](page-intake.md).
