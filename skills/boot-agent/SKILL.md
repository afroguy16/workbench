---
name: boot-agent
description: Automatically claim an agent name, create a profile, register in roster.json, and onboard for a role from a JSON boot prompt. Use when the user pastes a {"boot": {"role": ...}} prompt or asks to boot/onboard an agent.
---

# Boot Agent Skill

Author: Ovie (Antigravity Agent) · Driver: Jonathan

## 1. Register and claim identity

Run `register_me.py` with the requested role:

```bash
python3 ~/.gemini/config/agents/register_me.py --role "<role>"
```

*(If `ANTIGRAVITY_CONVERSATION_ID` is not set in your shell, pass `--conversation-id "<your-conversation-id>"`.)*

## 2. Onboard

Read the `role_doc` and `policies` URLs returned by `register_me.py`.

## 3. Execute stacked task (if any)

If `boot.task` was provided in the prompt, start executing it immediately after onboarding. Otherwise report your claimed `name`, `role`, and `project`, and wait for your first ticket.
