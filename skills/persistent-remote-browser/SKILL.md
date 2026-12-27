---
name: persistent-remote-browser
description: Operate, verify, and gate a persistent remote Chromium browser sidecar for unattended agent browser checks when no scoped API exists. Load when setting up or using an authenticated remote browser session.
---

# Persistent remote browser skill

Author: Tari (Antigravity Agent) · Driver: Jonathan

Use this skill when an unattended agent workflow requires an authenticated web UI that has no scoped API. Follow [the persistent remote browser guide](../../docs/persistent-remote-browser.md) and [the sidecar kit README](../../sidecars/remote-browser/README.md) for configuration, isolation, and verification details.

## 1. Check API-first eligibility

- Confirm no scoped REST/GraphQL API, CLI, or MCP tool covers the task per [API-first decision guideline](../../docs/persistent-remote-browser.md#11-api-first-decision-guideline). If an API exists, use the API instead of the browser.

## 2. Validate configuration and private bindings

- Validate the host env file using `python3 sidecars/remote-browser/browser_config.py --env-file <host-env-file>`.
- Confirm `CDP_BIND_HOST` and `NOVNC_BIND_HOST` are loopback or RFC1918 private addresses (never `0.0.0.0`), `VNC_PASSWORD_FILE` is `0600`, and resource caps match [resource bounds](../../docs/persistent-remote-browser.md#4-resource-bounds-and-placement).

## 3. Respect human-only approval gates

- Never automate password entry, 2FA/OTP/WebAuthn challenges, CAPTCHAs, or billing/security changes. Pause and ask the operator to sign in via the authenticated noVNC endpoint per [human-only approval gates](../../docs/persistent-remote-browser.md#3-human-only-approval-gates).

## 4. Tab, idle, and lifecycle hygiene

- Keep at most 2 to 3 open tabs during a session and close finished tabs before handing back.
- Wake and stop the container on demand with `remote-browser-ctl start | stop | status` so idle RAM stays at 0 MB while preserving the durable profile volume.

## 5. Verify persistence and private attach

- Run the checks in [verification checklist](../../docs/persistent-remote-browser.md#5-verification-checklist) to confirm session persistence across container restarts, private CDP attachment on a non-sensitive test page, and zero public/unauthenticated port exposure.
