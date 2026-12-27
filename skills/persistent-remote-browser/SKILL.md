---
name: persistent-remote-browser
description: Operate, sign into, drive, and reset a persistent remote Chromium browser sidecar for unattended agent checks when no scoped API exists. Load when starting, viewing, authenticating, or driving the shared remote browser.
---

# Persistent remote browser

Author: Tari (Antigravity Agent) · Driver: Jonathan

Use this skill when a workflow requires an authenticated web UI that has no scoped API. Follow [the persistent remote browser guide](../../docs/persistent-remote-browser.md) and [the sidecar kit README](../../sidecars/remote-browser/README.md) for isolation, resource limits, and setup details.

## 1. Check API-first eligibility

- Confirm no scoped REST/GraphQL API, CLI, or MCP tool covers the task per [API-first decision guideline](../../docs/persistent-remote-browser.md#11-api-first-decision-guideline). If an API exists, use the API instead of the browser.

## 2. Start, stop, and check status

- Use the scoped lifecycle helper (`remote-browser-ctl start`, `remote-browser-ctl stop`, `remote-browser-ctl status`) instead of direct Docker commands.
- Keep the container stopped when idle so memory usage drops to 0 MB while the durable profile volume preserves session state.

## 3. Private view and one-time sign-in

- Never automate password entry, 2FA/OTP/WebAuthn challenges, CAPTCHAs, or billing and security changes per [human-only approval gates](../../docs/persistent-remote-browser.md#3-human-only-approval-gates).
- For operator sign-in, forward the loopback viewer port over an SSH tunnel (`ssh -N -L 6080:127.0.0.1:6080 <user>@<host>`), open the local viewer URL in a browser, enter the VNC password, and sign into only the intended service.
- Nothing is copied from the operator's personal machine, and the SSH tunnel can be closed as soon as sign-in completes.
- Keep personal email and unrelated personal accounts out of the shared agent browser profile.

## 4. Drive the browser safely

- Agents attach through the private loopback automation endpoint (`http://127.0.0.1:9222` by default) and operate only on the authorized task and site.
- Never browse unintended personal accounts or perform unapproved writes, account changes, or billing actions.
- Keep at most 2 to 3 open tabs per session and close finished tabs before handing back or stopping the container.

## 5. Log out and clear data

- **Single site:** Sign out inside that site's UI and clear its site data/cookies in browser settings without disturbing other sessions.
- **Full profile reset:** Warning: a full reset permanently removes **all** saved sessions, cookies, and browser data across the entire profile. Obtain explicit driver or operator approval before proceeding, then stop the container (`remote-browser-ctl stop`), remove the named profile volume (`workbench_browser_profile` by default) on the host, and start a fresh container.

## 6. Validate configuration and verify

- Validate the host environment file with `python3 sidecars/remote-browser/browser_config.py --env-file <host-env-file>` and run the checks in [verification checklist](../../docs/persistent-remote-browser.md#5-verification-checklist) before relying on a new deployment.
