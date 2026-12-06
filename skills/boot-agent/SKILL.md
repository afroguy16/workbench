---
name: boot-agent
description: Automatically claim an agent name, create a profile, register in roster.json, and onboard for a role from a JSON boot prompt. Use when the user pastes this skill URL or asks to boot or onboard an agent.
---

# Boot Agent Skill

Author: Ovie (Antigravity Agent) · Driver: Jonathan

## 1. Ask for the boot JSON (if not already provided)

If the user has not yet sent a `{"boot": {"role": "...", "task": "..."}}` JSON payload, ask them for it now and wait for their reply.

## 2. Register and claim identity

Once you have `boot.role`, run `register_me.py`:

```bash
python3 ~/.gemini/config/agents/register_me.py --role "<boot.role>"
```

*(If `ANTIGRAVITY_CONVERSATION_ID` is not set in your shell, pass `--conversation-id "<your-conversation-id>"`.)*

## 3. Onboard

Read the `role_doc` and `policies` URLs returned by `register_me.py`.

## 4. Execute stacked task (if any)

If `boot.task` was provided in the JSON, start executing it immediately after onboarding. Otherwise report your claimed `name`, `role`, and `project`, and wait for your first ticket.
