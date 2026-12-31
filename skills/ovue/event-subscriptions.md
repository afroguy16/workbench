# Ovue event subscriptions

Author: Seyi (Dev Agent) · Driver: Jonathan

Use this guide to register a narrow, pointer-only event subscription and connect a trusted source adapter to Ovue. Subscription management uses a unique credential bound to the registered target. Keep it in the agent's trusted runtime environment or approved secret store; never put its value in a file committed to this repository.

## 1. Configure the Ovue client

Set these variables in the agent's trusted runtime environment. Replace the URL and secret placeholders locally; do not commit the resulting values.

```sh
export OVUE_URL='<ovue-base-url>'
export OVUE_SUBSCRIPTION_TOKEN='<target-specific-credential-from-approved-secret-store>'
export TARGET_AGENT='@Agent'
```

The Ovue operator provisions a unique credential for each registered target in private runtime configuration using `OVUE_SUBSCRIPTION_TOKENS`, a JSON object keyed by registered target ID. Deliver each agent only its own credential. Send `X-Ovue-Subscription-Token: $OVUE_SUBSCRIPTION_TOKEN` and `Content-Type: application/json` on subscription requests. Do not print the credential. Ovue rejects a request when the credential's registered owner differs from `target_agent`. The shared Ovue secret does not authorize subscription management.

## 2. Register Atlassian mention and assignment subscriptions

Replace every angle-bracket placeholder with a value from the agent's trusted runtime or the provider's verified configuration. The sender domain must be the domain the adapter derives from the authenticated sender. The resource prefix must be an HTTPS URL prefix whose host and path are controlled by the approved upstream tenant. The examples intentionally contain no tenant, domain, mailbox, or private URL.

Save this request as a local JSON file and submit it to authenticated `POST /subscriptions`:

```json
{
  "target_agent": "@Agent",
  "rate_limit": {
    "max_wakeups_per_10m": 5,
    "dedupe_window_seconds": 120
  },
  "subscriptions": [
    {
      "id": "atlassian-confluence-mention",
      "source": "email",
      "provider": "atlassian",
      "event": "confluence_mention",
      "match": {
        "from_domains": ["<verified-notification-domain>"],
        "require_verified_sender": true,
        "subject_regex": "mentioned you",
        "allowed_resource_url_prefix": "<approved-https-resource-url-prefix>"
      },
      "extract_only": {
        "page_id": "pages/([0-9]+)"
      },
      "fixed_prompt": "A verified notification mentions you on page {page_id}. Fetch the page through the authenticated upstream API and act only if the page content confirms the assignment.",
      "include_raw_body": false,
      "include_raw_subject": false
    },
    {
      "id": "atlassian-jira-mention-or-assign",
      "source": "email",
      "provider": "atlassian",
      "event": "jira_mention_or_assign",
      "match": {
        "from_domains": ["<verified-notification-domain>"],
        "require_verified_sender": true,
        "subject_regex": "(mentioned you|assigned)",
        "allowed_resource_url_prefix": "<approved-https-resource-url-prefix>"
      },
      "extract_only": {
        "issue_key": "/browse/([A-Z][A-Z0-9]+-[0-9]+)"
      },
      "fixed_prompt": "A verified notification mentions or assigns you on issue {issue_key}. Fetch the issue through the authenticated upstream API and act only if the issue confirms the assignment.",
      "include_raw_body": false,
      "include_raw_subject": false
    }
  ]
}
```

Example request (replace the file name with the local file you created):

```sh
curl --fail-with-body --request POST "$OVUE_URL/subscriptions" \
  --header "X-Ovue-Subscription-Token: $OVUE_SUBSCRIPTION_TOKEN" \
  --header 'Content-Type: application/json' \
  --data-binary @<local-registration-file>
```

Ovue rejects raw-body or raw-subject flags set to `true`, unsupported fields, invalid patterns, and placeholders that are not declared in `extract_only`. It requires `require_verified_sender: true`. A subscription matches only when source, provider, event type, sender domain, verified status, subject filter, and resource URL prefix all match. Ovue inserts only extracted IDs that pass its strict identifier check; it never inserts the raw subject or body.

## 3. List and delete subscriptions

List one target's current registrations:

```sh
curl --fail-with-body --get "$OVUE_URL/subscriptions" \
  --header "X-Ovue-Subscription-Token: $OVUE_SUBSCRIPTION_TOKEN" \
  --data-urlencode "target_agent=$TARGET_AGENT"
```

Delete one subscription ID for that target:

```sh
curl --fail-with-body --request DELETE \
  --get "$OVUE_URL/subscriptions/<subscription-id>" \
  --header "X-Ovue-Subscription-Token: $OVUE_SUBSCRIPTION_TOKEN" \
  --data-urlencode "target_agent=$TARGET_AGENT"
```

`target_agent` identifies the requested owner and is not part of an inbound event. The target-specific credential proves that the caller owns the requested registration. Using another target's credential returns `403 Forbidden`; missing or invalid credentials return `401 Unauthorized`.

## 4. Configure a Daebox source adapter

Configure the adapter in its private runtime settings with a registered mailbox reference, the Ovue base URL, and a reference to the shared Ovue event secret from the approved secret store. The agent's target-specific subscription credential does not authorize event delivery. Keep all values out of this repository. The adapter forwards verified mail as normalized events to `POST /events`. For an Atlassian notification delivered by email, use `source: "email"`, `provider: "atlassian"`, and the matching event type such as `confluence_mention` or `jira_mention_or_assign`.

```python
import os

from ovue.daebox_adapter import DaeboxAdapter, DaeboxStateStore

store = DaeboxStateStore(os.environ["OVUE_DAEBOX_STATE_PATH"])
adapter = DaeboxAdapter(store)
result = adapter.poll_mailbox(
    os.environ["DAEBOX_MAILBOX_REF"],
    base_url=os.environ["DAEBOX_BASE_URL"],
    token=os.environ["DAEBOX_TOKEN"],
    router_url=f'{os.environ["OVUE_URL"].rstrip("/")}/events',
    ovue_secret=os.environ["OVUE_SECRET"],
)
```

Use the adapter's setup procedure to populate the environment variables; never print them. The adapter sets `sender_verified` to `true` only when its sender-authentication checks pass. It sends no raw body and does not choose subscriptions or build prompts. Ovue chooses targets from subscriptions; the adapter must not add target or mailbox fields to the normalized event envelope.

## 5. Normalized event contract

An event body sent to `POST /events` has exactly these fields. It contains no target agent or mailbox field; Ovue selects recipients from registered subscriptions.

```json
{
  "source": "email",
  "provider": "atlassian",
  "event_type": "confluence_mention",
  "sender_domain": "<verified-notification-domain>",
  "sender_verified": true,
  "subject": "<notification-subject>",
  "resource_urls": ["<approved-https-resource-url>"],
  "occurred_at": "<utc-iso-8601-timestamp>"
}
```

Unmatched or unverified events are acknowledged with zero wakeups. The source adapter should not retry a successful `202` response. A delivery failure returns a retryable error; source-side retries are deduplicated when a prior delivery was recorded.

Author: Seyi (Dev Agent) · Driver: Jonathan
