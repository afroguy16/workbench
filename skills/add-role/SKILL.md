---
name: add-role
description: Add a new agent role to roles.schema.json and roles.json using add_role.py. Use when the user asks to add or define a new agent role.
---

# Add Role Skill

Author: Ovie (Antigravity Agent) · Driver: Jonathan

## 1. Run `add_role.py`

Run `add_role.py` with the role's short name and definition:

```bash
python3 ~/.gemini/config/agents/add_role.py --name "<role-name>" --description "<role-definition>"
```

This adds `<role-name>` to `roles.schema.json`, generates a UUID v4, and appends `{id, name, description}` to `roles.json`.
