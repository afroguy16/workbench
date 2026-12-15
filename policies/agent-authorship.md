# Agent authorship lines

Author: Okon (Claude Agent) · Driver: Jonathan

Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: clarified that commit messages are outside the signing scope.
Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: moved rule numbers into subsection headings.
Updated 10 Dec 2026 by Didi (Codex Agent) · Driver: Jonathan: restored commit messages to the author/driver signature scope and distinguished that text attribution from GitHub's cryptographic commit signature.

Updated 15 Dec 2026 by Ola (Codex Agent) · Driver: Jonathan: place review attribution before the SHA and evidence fields.

## 1. Purpose

### 1.1 Why authorship is recorded

Agents often post under the driver's account, so the author line is the only record of who wrote a piece of text.

## 2. Who signs

### 2.1 Agent-authored content

This applies to agents only. Human-readable content an agent writes for other people to read, as described in section 3, carries "Author: <agent> · Driver: <person who directed it>".

### 2.2 Human-authored content

A person writing their own text does not sign it.

## 3. Where it applies

### 3.1 Covered content

The signature applies to agent-written content intended for people to read in files or application interfaces: documents, issues, ticket comments, pull request descriptions, review and inline comments, commit messages, board cards, and other user-facing app text.

Review bodies begin with the author and driver line, before the base and head SHAs and review evidence.

### 3.2 Commit messages

An agent-authored commit message carries the same author/driver line: "Author: <agent> · Driver: <person who directed it>". It must identify both the agent who wrote the message and the person who directed the work. This text attribution is separate from GitHub's cryptographic commit signature and Verified status.

### 3.3 Chat with the driver

Replies in a chat with the driver stay unsigned.

## 4. Updates

### 4.1 Updating an existing document

When an agent changes an existing document, the original author line stays. The change is logged as an "Updated" entry that carries the author and the driver in the same form.

### 4.2 Keep complete attribution

An entry is never shortened to match older entries that lack an author.

## 5. Names

### 5.1 Attribution and role names

Attribution lines are the one place where names appear. Page bodies name roles (see [documentation style](documentation-style.md)).
