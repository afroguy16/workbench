"""Thin, decoupled Daebox email source adapter for Ovue's Event Subscription Router."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from email.utils import parseaddr
import html
import json
from pathlib import Path
import re
import threading
from typing import Callable, Optional
import urllib.error
import urllib.parse
import urllib.request

from .wakeup_store import atomic_write_json, now_utc, timestamp


HTTPS_URL_RE = re.compile(r"https://[^\s<>'\"`\)\]]+")
AUTH_RESULT_RE = re.compile(r"\b(spf|dkim)=([a-z]+)\b", re.IGNORECASE)
MAX_SEEN_IDS_PER_MAILBOX = 1000


class DaeboxAdapterError(ValueError):
    """Invalid Daebox configuration, message payload, or state."""


def extract_sender_domain(raw_sender: object) -> str:
    """Return the normalized lowercase sender domain from an email From header."""
    if not isinstance(raw_sender, str):
        return ""
    _, addr = parseaddr(raw_sender)
    addr = addr.strip().lower()
    if "@" not in addr:
        return ""
    return addr.rsplit("@", 1)[1].strip()


def is_sender_verified(message: dict) -> bool:
    """Require both stored SPF and DKIM results to pass; missing is unverified."""
    if message.get("sender_verified") is False:
        return False
    auth = message.get("auth") if isinstance(message.get("auth"), dict) else message.get("auth_results")
    auth = auth if isinstance(auth, dict) else {}
    spf = message.get("spf_result", message.get("spf", auth.get("spf_result", auth.get("spf"))))
    dkim = message.get("dkim_result", message.get("dkim", auth.get("dkim_result", auth.get("dkim"))))
    spf_norm = spf.strip().lower() if isinstance(spf, str) else None
    dkim_norm = dkim.strip().lower() if isinstance(dkim, str) else None

    def all_reported_results_pass(method: str) -> Optional[bool]:
        key = f"{method}_results"
        if key not in message:
            return None
        results = message[key]
        if not isinstance(results, list) or not results:
            return False
        for item in results:
            if not isinstance(item, dict) or not isinstance(item.get("result"), str):
                return False
            if item["result"].strip().lower() != "pass":
                return False
        return True

    spf_array = all_reported_results_pass("spf")
    dkim_array = all_reported_results_pass("dkim")
    if spf_array is not None or dkim_array is not None:
        return spf_array is True and dkim_array is True

    auth_header = message.get("authentication_results")
    if isinstance(auth_header, str) and auth_header.strip():
        header_results: dict[str, set[str]] = {"spf": set(), "dkim": set()}
        for method, result in AUTH_RESULT_RE.findall(auth_header):
            header_results[method.lower()].add(result.lower())
        # A header is useful only when it explicitly reports both methods and
        # every reported identity/signature passes. Partial or mixed results fail closed.
        if not header_results["spf"] or not header_results["dkim"]:
            return False
        if header_results["spf"] != {"pass"} or header_results["dkim"] != {"pass"}:
            return False
        if spf_norm is None and dkim_norm is None:
            return True

    return spf_norm == "pass" and dkim_norm == "pass"


def extract_resource_urls(message: dict) -> list[str]:
    """Collect up to 50 deduplicated https:// URLs from links and message bodies."""
    seen: set[str] = set()
    urls: list[str] = []

    def add_url(candidate: object) -> None:
        if len(urls) >= 50 or not isinstance(candidate, str):
            return
        cleaned = html.unescape(candidate.strip()).rstrip(".,;:")
        if cleaned.startswith("https://") and len(cleaned) <= 2048 and cleaned not in seen:
            seen.add(cleaned)
            urls.append(cleaned)

    raw_links = message.get("links")
    if isinstance(raw_links, list):
        for link in raw_links:
            add_url(link)

    for field in ("text_body", "html_body"):
        body = message.get(field)
        if isinstance(body, str) and body:
            for match in HTTPS_URL_RE.findall(body):
                add_url(match)
    return urls


def _occurred_at_iso(raw_ts: object) -> str:
    if isinstance(raw_ts, (int, float)) and not isinstance(raw_ts, bool):
        return timestamp(datetime.fromtimestamp(float(raw_ts), tz=timezone.utc))
    if isinstance(raw_ts, str) and raw_ts.strip():
        try:
            parsed = datetime.fromisoformat(raw_ts.strip().replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                return timestamp(parsed)
        except ValueError:
            pass
    return timestamp(now_utc())


def infer_provider_and_event(sender_domain: str, subject: str, resource_urls: list[str]) -> tuple[str, str]:
    """Infer a provider/event_type hint for the subscription router."""
    domain = sender_domain.lower()
    subj_lower = subject.lower()
    if domain == "atlassian.net" or domain.endswith(".atlassian.net") or domain in {
        "atlassian.com",
        "mailer.atlassian.com",
    }:
        if any("/wiki/" in url for url in resource_urls) or "confluence" in subj_lower:
            return "atlassian", "confluence_mention"
        if any("/browse/" in url for url in resource_urls) or "jira" in subj_lower:
            return "atlassian", "jira_mention_or_assign"
        return "atlassian", "atlassian_notification"
    return (domain or "email"), "email_received"


def normalize_daebox_message(message: dict) -> dict:
    """Convert one Daebox message record into Ovue's exact 8-field normalized event envelope."""
    if not isinstance(message, dict):
        raise DaeboxAdapterError("Daebox message must be an object")
    sender_domain = extract_sender_domain(message.get("sender"))
    if not sender_domain:
        raise DaeboxAdapterError("Daebox message is missing a valid sender domain")
    subject = str(message.get("subject") or "").strip()[:4096]
    resource_urls = extract_resource_urls(message)
    provider, event_type = infer_provider_and_event(sender_domain, subject, resource_urls)
    return {
        "source": "email",
        "provider": provider,
        "event_type": event_type,
        "sender_domain": sender_domain,
        "sender_verified": is_sender_verified(message),
        "subject": subject,
        "resource_urls": resource_urls,
        "occurred_at": _occurred_at_iso(message.get("received_at")),
    }


class DaeboxStateStore:
    """Persist per-mailbox polling cursors and seen message IDs atomically."""

    def __init__(self, path: str):
        self.path = Path(path).expanduser()
        self._lock = threading.RLock()
        self._data = self._load()

    def _load(self) -> dict:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"version": 1, "mailboxes": {}}
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DaeboxAdapterError("Daebox adapter state storage is unavailable or invalid") from exc
        if not isinstance(raw, dict) or raw.get("version") != 1 or not isinstance(raw.get("mailboxes"), dict):
            raise DaeboxAdapterError("Daebox adapter state storage is unavailable or invalid")
        return raw

    def _save(self) -> None:
        atomic_write_json(self.path, self._data, prefix=".daebox-adapter-", compact=True)

    def cursor(self, mailbox: str) -> tuple[Optional[float], set[str]]:
        with self._lock:
            entry = self._data["mailboxes"].get(mailbox, {})
            since = entry.get("since")
            seen = set(entry.get("seen_ids", []))
            return (float(since) if isinstance(since, (int, float)) else None), seen

    def record_processed(self, mailbox: str, message_id: str, received_at: object) -> None:
        with self._lock:
            snapshot = deepcopy(self._data)
            entry = self._data["mailboxes"].setdefault(mailbox, {"since": None, "seen_ids": []})
            seen_list = list(entry.get("seen_ids", []))
            if message_id and message_id not in seen_list:
                seen_list.append(message_id)
                if len(seen_list) > MAX_SEEN_IDS_PER_MAILBOX:
                    seen_list = seen_list[-MAX_SEEN_IDS_PER_MAILBOX:]
            entry["seen_ids"] = seen_list
            if isinstance(received_at, (int, float)) and not isinstance(received_at, bool):
                prev = entry.get("since")
                if prev is None or float(received_at) > float(prev):
                    entry["since"] = float(received_at)
            try:
                self._save()
            except OSError:
                self._data = snapshot
                raise


def fetch_daebox_messages(
    base_url: str,
    token: str,
    *,
    since: Optional[float] = None,
    limit: int = 50,
    timeout: float = 10.0,
) -> list[dict]:
    """Fetch messages from Daebox's authenticated /api/messages endpoint."""
    params = {"limit": str(max(1, min(int(limit), 100)))}
    if since is not None:
        params["since"] = str(since)
    url = f"{base_url.rstrip('/')}/api/messages?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if isinstance(payload, dict) and isinstance(payload.get("messages"), list):
        return payload["messages"]
    if isinstance(payload, list):
        return payload
    raise DaeboxAdapterError("Unexpected Daebox /api/messages response shape")


def submit_to_ovue_router(
    router_url: str,
    ovue_secret: str,
    envelope: dict,
    *,
    timeout: float = 10.0,
) -> tuple[int, dict]:
    """Submit a normalized event envelope to Ovue's Event Subscription Router."""
    req = urllib.request.Request(
        router_url,
        data=json.dumps(envelope).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-Ovue-Secret": ovue_secret,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return resp.status, body if isinstance(body, dict) else {"ok": True}
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode("utf-8"))
        except Exception:
            body = {"ok": False, "error": str(exc)}
        return exc.code, body


class DaeboxAdapter:
    """Poll registered Daebox mailboxes and forward normalized events to Ovue."""

    def __init__(
        self,
        state_store: DaeboxStateStore,
        *,
        fetcher: Callable[..., list[dict]] = fetch_daebox_messages,
        submitter: Optional[Callable[[dict], tuple[int, dict]]] = None,
    ):
        self.state_store = state_store
        self.fetcher = fetcher
        self.submitter = submitter

    def poll_mailbox(
        self,
        mailbox: str,
        *,
        base_url: str = "",
        token: str = "",
        router_url: str = "",
        ovue_secret: str = "",
        limit: int = 50,
    ) -> dict:
        mailbox_key = mailbox.strip().lower()
        if not mailbox_key:
            raise DaeboxAdapterError("'mailbox' is required")
        since, seen_ids = self.state_store.cursor(mailbox_key)
        messages = self.fetcher(base_url, token, since=since, limit=limit)
        # Process oldest-first so cursor advances deterministically.
        ordered = sorted(
            messages,
            key=lambda item: (float(item.get("received_at") or 0), str(item.get("id") or "")),
        )

        submitted = 0
        skipped = 0
        for msg in ordered:
            msg_id = str(msg.get("id") or "")
            if msg_id and msg_id in seen_ids:
                skipped += 1
                continue
            envelope = normalize_daebox_message(msg)
            if self.submitter is not None:
                status, _ = self.submitter(envelope)
            else:
                status, _ = submit_to_ovue_router(router_url, ovue_secret, envelope)
            if not (isinstance(status, int) and 200 <= status < 300):
                raise DaeboxAdapterError(f"Ovue router rejected event with HTTP {status}")
            self.state_store.record_processed(mailbox_key, msg_id, msg.get("received_at"))
            if msg_id:
                seen_ids.add(msg_id)
            submitted += 1
        return {"mailbox": mailbox_key, "fetched": len(messages), "submitted": submitted, "skipped": skipped}
