"""Default-deny event subscriptions with static prompts and pointer-only wakeups."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import hmac
import json
from pathlib import Path
import re
import threading
from typing import Callable, Optional
from urllib.parse import urlsplit

from .messaging.models import Message
from .messaging.routing import Route
from .registry.identity import find_registered_agent, resolve_handle
from .wakeup_store import atomic_write_json, now_utc, parse_timestamp, timestamp


class EventRouterError(ValueError):
    """Invalid event envelope, subscription, or event-router state."""


class InvalidSubscriptionCredential(EventRouterError):
    """Missing or unrecognized target-scoped subscription credential."""


class SubscriptionTargetMismatch(EventRouterError):
    """Credential owner does not match the requested subscription target."""


_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_LABEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")
_DOMAIN = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?$")
_EMAIL_LOCAL = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}$")
_PLACEHOLDER = re.compile(r"\{([A-Za-z][A-Za-z0-9_]*)\}")
_MAX_SUBSCRIPTIONS = 100
_MAX_RESOURCE_URLS = 50
_MAX_RECENT_EVENTS = 2000


def _safe_pattern(value: object, field: str, *, capture: bool = False) -> str:
    if not isinstance(value, str) or not value or len(value) > 256 or not value.isprintable():
        raise EventRouterError(f"'{field}' must be a printable regular expression of at most 256 characters")
    if "(?" in value or re.search(r"\\[1-9]", value):
        raise EventRouterError(f"'{field}' uses an unsupported regular expression feature")
    if re.search(r"\([^()]*[+*{][^()]*\)[+*{]", value):
        raise EventRouterError(f"'{field}' cannot repeat a quantified group")
    try:
        compiled = re.compile(value)
    except re.error:
        raise EventRouterError(f"'{field}' is not a valid regular expression") from None
    if capture and compiled.groups != 1:
        raise EventRouterError(f"Every 'extract_only' pattern must have exactly one capture group")
    return value


def _normalize_email(value: object, *, field: str) -> str:
    if not isinstance(value, str):
        raise EventRouterError(f"'{field}' must be a valid email address")
    candidate = value.strip().lower()
    if not candidate or len(candidate) > 320 or "@" not in candidate or any(ch.isspace() for ch in candidate):
        raise EventRouterError(f"'{field}' must be a valid email address")
    local, domain = candidate.split("@", 1)
    domain_clean = domain.rstrip(".")
    if not _EMAIL_LOCAL.fullmatch(local) or not _DOMAIN.fullmatch(domain_clean or ""):
        raise EventRouterError(f"'{field}' must be a valid email address")
    return f"{local}@{domain_clean}"


def parse_event(data: object) -> dict:
    """Validate the source-agnostic event envelope; never retain raw body text."""
    required_fields = {
        "source", "provider", "event_type", "sender_domain", "sender_verified",
        "subject", "resource_urls", "occurred_at",
    }
    allowed_fields = required_fields | {"recipient"}
    if not isinstance(data, dict) or not required_fields.issubset(data) or not set(data).issubset(allowed_fields):
        raise EventRouterError("Event must contain exactly the normalized event fields")
    for field in ("source", "provider", "event_type"):
        value = data[field]
        if not isinstance(value, str) or not _LABEL.fullmatch(value):
            raise EventRouterError(f"'{field}' must be a valid event label")
    domain = data["sender_domain"]
    if not isinstance(domain, str) or not _DOMAIN.fullmatch(domain.rstrip(".") or ""):
        raise EventRouterError("'sender_domain' must be a domain name")
    if isinstance(data["sender_verified"], bool) is False:
        raise EventRouterError("'sender_verified' must be a boolean")
    subject = data["subject"]
    if not isinstance(subject, str) or len(subject) > 4096:
        raise EventRouterError("'subject' must be a string of at most 4096 characters")
    urls = data["resource_urls"]
    if not isinstance(urls, list) or len(urls) > _MAX_RESOURCE_URLS:
        raise EventRouterError("'resource_urls' must be an array of at most 50 URLs")
    if any(not isinstance(url, str) or not url or len(url) > 2048 for url in urls):
        raise EventRouterError("Every resource URL must be a non-empty string of at most 2048 characters")
    occurred = parse_timestamp(data["occurred_at"], field="occurred_at", error_cls=EventRouterError)
    normalized = {
        "source": data["source"],
        "provider": data["provider"],
        "event_type": data["event_type"],
        "sender_domain": domain.rstrip(".").lower(),
        "sender_verified": data["sender_verified"],
        "subject": subject,
        "resource_urls": list(urls),
        "occurred_at": timestamp(occurred),
    }
    if "recipient" in data:
        normalized["recipient"] = _normalize_email(data["recipient"], field="recipient")
    return normalized


def _prefix_parts(value: object, field: str) -> tuple:
    if not isinstance(value, str) or not value or len(value) > 2048:
        raise EventRouterError(f"'{field}' must be an HTTP or HTTPS resource URL prefix")
    try:
        parts = urlsplit(value)
        if (
            parts.scheme.lower() not in {"http", "https"}
            or not parts.hostname or parts.username or parts.password
            or parts.query or parts.fragment
        ):
            raise ValueError
        port = parts.port
        if port is not None and not 1 <= port <= 65535:
            raise ValueError
    except (ValueError, TypeError):
        raise EventRouterError(f"'{field}' must be an HTTP or HTTPS resource URL prefix") from None
    return parts


def _within_prefix(url: str, prefix: str) -> bool:
    try:
        candidate, base = urlsplit(url), _prefix_parts(prefix, "allowed_resource_url_prefix")
        if (
            candidate.scheme.lower() != base.scheme.lower()
            or (candidate.hostname or "").lower() != (base.hostname or "").lower()
            or candidate.port != base.port
            or candidate.username or candidate.password
        ):
            return False
        base_path = base.path or "/"
        if not base_path.endswith("/"):
            base_path += "/"
        return candidate.path == base.path or candidate.path.startswith(base_path)
    except (ValueError, TypeError):
        return False


def validate_subscription(data: object) -> dict:
    fields = {
        "id", "source", "provider", "event", "match", "extract_only", "fixed_prompt",
        "include_raw_body", "include_raw_subject",
    }
    if not isinstance(data, dict) or set(data) != fields:
        raise EventRouterError("Subscription must contain exactly the supported fields")
    for field in ("id", "source", "provider", "event"):
        if not isinstance(data[field], str) or not _LABEL.fullmatch(data[field]):
            raise EventRouterError(f"'{field}' must be a valid subscription label")
    if data["include_raw_body"] is not False or data["include_raw_subject"] is not False:
        raise EventRouterError("Raw body and subject interpolation must remain false")

    match = data["match"]
    required_match_fields = {"from_domains", "require_verified_sender", "subject_regex", "allowed_resource_url_prefix"}
    allowed_match_fields = required_match_fields | {"recipients"}
    if not isinstance(match, dict) or not required_match_fields.issubset(match) or not set(match).issubset(allowed_match_fields):
        raise EventRouterError("'match' must contain the supported event filters")
    domains = match["from_domains"]
    if not isinstance(domains, list) or not domains or len(domains) > 50:
        raise EventRouterError("'from_domains' must be a non-empty array of domains")
    clean_domains = []
    for domain in domains:
        if not isinstance(domain, str) or not _DOMAIN.fullmatch(domain.rstrip(".") or ""):
            raise EventRouterError("Every 'from_domains' item must be a domain name")
        clean_domains.append(domain.rstrip(".").lower())
    clean_recipients = None
    if "recipients" in match:
        recipients = match["recipients"]
        if not isinstance(recipients, list) or not recipients or len(recipients) > 50:
            raise EventRouterError("'recipients' must be a non-empty array of email addresses")
        clean_recipients = [_normalize_email(item, field="recipients") for item in recipients]
    require_verified = match["require_verified_sender"]
    if require_verified is not True:
        raise EventRouterError("Subscriptions must require a verified sender")
    subject_regex = _safe_pattern(match["subject_regex"], "subject_regex")
    prefix = match["allowed_resource_url_prefix"]
    _prefix_parts(prefix, "allowed_resource_url_prefix")

    extract = data["extract_only"]
    if not isinstance(extract, dict) or not extract or len(extract) > 20:
        raise EventRouterError("'extract_only' must be a non-empty object of strict ID patterns")
    clean_extract = {}
    for name, pattern in extract.items():
        if not isinstance(name, str) or not _ID.fullmatch(name):
            raise EventRouterError("Every 'extract_only' name must be a valid identifier")
        clean_extract[name] = _safe_pattern(pattern, f"extract_only.{name}", capture=True)

    prompt = data["fixed_prompt"]
    if not isinstance(prompt, str) or not prompt or len(prompt) > 2000 or not prompt.isprintable():
        raise EventRouterError("'fixed_prompt' must be a printable string of at most 2000 characters")
    placeholders = _PLACEHOLDER.findall(prompt)
    if len(placeholders) != len(set(placeholders)) or any(name not in clean_extract for name in placeholders):
        raise EventRouterError("'fixed_prompt' may interpolate only declared extracted IDs")
    residue = _PLACEHOLDER.sub("", prompt)
    if "{" in residue or "}" in residue:
        raise EventRouterError("'fixed_prompt' contains an invalid placeholder")

    match_spec = {
        "from_domains": sorted(set(clean_domains)),
        "require_verified_sender": require_verified,
        "subject_regex": subject_regex,
        "allowed_resource_url_prefix": prefix,
    }
    if clean_recipients is not None:
        match_spec["recipients"] = sorted(set(clean_recipients))

    return {
        "id": data["id"],
        "source": data["source"],
        "provider": data["provider"],
        "event": data["event"],
        "match": match_spec,
        "extract_only": clean_extract,
        "fixed_prompt": prompt,
        "include_raw_body": False,
        "include_raw_subject": False,
    }


def validate_rate_limit(data: object) -> dict:
    fields = {"max_wakeups_per_10m", "dedupe_window_seconds"}
    if not isinstance(data, dict) or set(data) != fields:
        raise EventRouterError("'rate_limit' must contain max_wakeups_per_10m and dedupe_window_seconds")
    maximum, dedupe = data["max_wakeups_per_10m"], data["dedupe_window_seconds"]
    if isinstance(maximum, bool) or not isinstance(maximum, int) or not 1 <= maximum <= 1000:
        raise EventRouterError("'max_wakeups_per_10m' must be an integer from 1 to 1000")
    if isinstance(dedupe, bool) or not isinstance(dedupe, int) or not 1 <= dedupe <= 86400:
        raise EventRouterError("'dedupe_window_seconds' must be an integer from 1 to 86400")
    return {"max_wakeups_per_10m": maximum, "dedupe_window_seconds": dedupe}


def _resolve_target(value: object, registry) -> tuple[str, str]:
    if not isinstance(value, str) or not value.strip():
        raise EventRouterError("'target_agent' must be a registered agent handle or ID")
    try:
        conversation_id = resolve_handle(value, registry.agent_handles, "target agent")
    except ValueError:
        raise EventRouterError("'target_agent' must be a registered agent handle or ID") from None
    agent = find_registered_agent(registry, conversation_id)
    if agent is None:
        raise EventRouterError("'target_agent' must be a registered agent handle or ID")
    name = agent.get("name")
    if not isinstance(name, str) or not name:
        raise EventRouterError("Target agent identity is unavailable")
    return conversation_id, f"@{name}"


def authorize_subscription_target(headers, target: object, registry, tokens: dict[str, str]) -> str:
    """Authenticate a target-scoped credential and bind it to the requested target."""
    supplied = headers.get("X-Ovue-Subscription-Token", "").strip()
    if not supplied or not tokens:
        raise InvalidSubscriptionCredential
    owners = [target_id for target_id, expected in tokens.items()
              if hmac.compare_digest(supplied, expected)]
    if len(owners) != 1:
        raise InvalidSubscriptionCredential
    try:
        requested_id, _ = _resolve_target(target, registry)
    except EventRouterError:
        raise
    if owners[0] != requested_id:
        raise SubscriptionTargetMismatch
    return requested_id


def _subscription_matches(subscription: dict, event: dict) -> Optional[dict]:
    if (
        event["source"] != subscription["source"]
        or event["provider"] != subscription["provider"]
        or event["event_type"] != subscription["event"]
    ):
        return None
    filters = subscription["match"]
    allowed_recipients = filters.get("recipients")
    if allowed_recipients is not None:
        event_recipient = event.get("recipient")
        if not event_recipient or event_recipient not in allowed_recipients:
            return None
    domain = event["sender_domain"]
    if not any(domain == allowed or domain.endswith("." + allowed) for allowed in filters["from_domains"]):
        return None
    if filters["require_verified_sender"] and event["sender_verified"] is not True:
        return None
    if re.search(filters["subject_regex"], event["subject"]) is None:
        return None

    allowed_urls = [url for url in event["resource_urls"] if _within_prefix(
        url, filters["allowed_resource_url_prefix"]
    )]
    if not allowed_urls:
        return None
    extracted = {}
    for name, pattern in subscription["extract_only"].items():
        values = set()
        for url in allowed_urls:
            found = re.search(pattern, url)
            if found is not None:
                value = found.group(1)
                if _ID.fullmatch(value):
                    values.add(value)
        if len(values) != 1:
            return None
        extracted[name] = values.pop()
    return extracted


def _event_fingerprint(event: dict) -> str:
    value = {
        "source": event["source"], "provider": event["provider"],
        "event_type": event["event_type"], "sender_domain": event["sender_domain"],
        "subject": event["subject"], "resource_urls": event["resource_urls"],
    }
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class EventSubscriptionStore:
    """Persist private subscription specs and per-agent wakeup limits atomically."""

    def __init__(self, path: str):
        self.path = Path(path).expanduser()
        self._lock = threading.RLock()
        self._data = self._load()

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"version": 1, "agents": {}}
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            raise EventRouterError("Event subscription storage is unavailable or invalid") from None
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("agents"), dict):
            raise EventRouterError("Event subscription storage is unavailable or invalid")
        for agent_id, record in data["agents"].items():
            if not isinstance(agent_id, str) or not isinstance(record, dict):
                raise EventRouterError("Event subscription storage is unavailable or invalid")
            try:
                record["rate_limit"] = validate_rate_limit(record.get("rate_limit"))
                records = record.get("subscriptions")
                if not isinstance(records, list):
                    raise EventRouterError("Event subscription storage is unavailable or invalid")
                record["subscriptions"] = [validate_subscription(item) for item in records]
                recent = record.get("recent_wakeups", [])
                if not isinstance(recent, list) or any(
                    not isinstance(item, dict) or not isinstance(item.get("fingerprint"), str)
                    for item in recent
                ):
                    raise EventRouterError("Event subscription storage is unavailable or invalid")
                for item in recent:
                    parse_timestamp(item.get("at"), field="recent_wakeup.at", error_cls=EventRouterError)
            except EventRouterError:
                raise EventRouterError("Event subscription storage is unavailable or invalid") from None
        return data

    def _save(self) -> None:
        atomic_write_json(self.path, self._data, prefix=".event-subscriptions-", compact=True)

    def register(self, data: object, registry) -> dict:
        fields = {"target_agent", "rate_limit", "subscriptions"}
        if not isinstance(data, dict) or set(data) != fields:
            raise EventRouterError("Registration must contain target_agent, rate_limit, and subscriptions")
        target_id, target_name = _resolve_target(data["target_agent"], registry)
        rate_limit = validate_rate_limit(data["rate_limit"])
        items = data["subscriptions"]
        if not isinstance(items, list) or not items or len(items) > _MAX_SUBSCRIPTIONS:
            raise EventRouterError("'subscriptions' must be an array of 1 to 100 subscriptions")
        subscriptions = [validate_subscription(item) for item in items]
        if len({item["id"] for item in subscriptions}) != len(subscriptions):
            raise EventRouterError("Subscription IDs must be unique within a registration")
        with self._lock:
            existing = self._data["agents"].get(target_id)
            current = deepcopy(existing) if existing else {"rate_limit": rate_limit, "subscriptions": [], "recent_wakeups": []}
            by_id = {item["id"]: item for item in current["subscriptions"]}
            for item in subscriptions:
                if item["id"] in by_id and by_id[item["id"]] != item:
                    raise EventRouterError("A subscription with this ID already exists")
                by_id[item["id"]] = item
            current["rate_limit"] = rate_limit
            current["subscriptions"] = list(by_id.values())
            self._data["agents"][target_id] = current
            try:
                self._save()
            except OSError:
                if existing is None:
                    self._data["agents"].pop(target_id, None)
                else:
                    self._data["agents"][target_id] = existing
                raise
            return {"target_agent": target_name, **deepcopy(current)}

    def list_for(self, target: object, registry) -> Optional[dict]:
        target_id, target_name = _resolve_target(target, registry)
        with self._lock:
            record = self._data["agents"].get(target_id)
            if record is None:
                return {"target_agent": target_name, "rate_limit": None, "subscriptions": []}
            return {"target_agent": target_name, **deepcopy(record)}

    def delete(self, target: object, subscription_id: str, registry) -> bool:
        target_id, _ = _resolve_target(target, registry)
        if not isinstance(subscription_id, str) or not _ID.fullmatch(subscription_id):
            return False
        with self._lock:
            record = self._data["agents"].get(target_id)
            if record is None or not any(item["id"] == subscription_id for item in record["subscriptions"]):
                return False
            snapshot = deepcopy(record)
            record["subscriptions"] = [item for item in record["subscriptions"] if item["id"] != subscription_id]
            if not record["subscriptions"]:
                self._data["agents"].pop(target_id, None)
            try:
                self._save()
            except OSError:
                self._data["agents"][target_id] = snapshot
                raise
            return True

    def route(self, data: object, registry, sender: Callable, at: Optional[datetime] = None) -> tuple[int, dict]:
        try:
            event = parse_event(data)
        except EventRouterError as exc:
            return 400, {"ok": False, "error": str(exc)}
        at = at or now_utc()
        fingerprint = _event_fingerprint(event)
        matches = []
        with self._lock:
            for target_id, record in self._data["agents"].items():
                if find_registered_agent(registry, target_id) is None:
                    continue
                for subscription in sorted(record["subscriptions"], key=lambda item: item["id"]):
                    extracted = _subscription_matches(subscription, event)
                    if extracted is not None:
                        matches.append((target_id, record, subscription, extracted))
                        break
            if not matches:
                return 202, {"ok": True, "matched_subscriptions": 0, "wakeups": 0}

            dispatched = 0
            failed = False
            suppressed = 0
            for target_id, record, subscription, extracted in matches:
                cutoff = at - timedelta(minutes=10)
                recent = []
                for item in record["recent_wakeups"]:
                    try:
                        when = parse_timestamp(item["at"], field="recent_wakeup.at", error_cls=EventRouterError)
                    except EventRouterError:
                        continue
                    if when >= cutoff:
                        recent.append(item)
                record["recent_wakeups"] = recent
                dedupe_window = record["rate_limit"]["dedupe_window_seconds"]
                duplicate = any(
                    item["fingerprint"] == fingerprint
                    and at - parse_timestamp(item["at"], field="recent_wakeup.at") < timedelta(seconds=dedupe_window)
                    for item in recent
                )
                if duplicate or len(recent) >= record["rate_limit"]["max_wakeups_per_10m"]:
                    suppressed += 1
                    continue
                prompt = subscription["fixed_prompt"].format_map(extracted)
                try:
                    status, body = sender(target_id, prompt)
                except Exception:
                    status, body = 500, {}
                if not 200 <= status < 300 or not isinstance(body, dict) or body.get("ok") is not True:
                    failed = True
                    continue
                record["recent_wakeups"].append({"fingerprint": fingerprint, "at": timestamp(at)})
                record["recent_wakeups"] = record["recent_wakeups"][-_MAX_RECENT_EVENTS:]
                dispatched += 1
                try:
                    self._save()
                except OSError:
                    failed = True
                    break
        if failed:
            return 503, {"ok": False, "error": "Event delivery failed; retry is safe"}
        return 202, {"ok": True, "matched_subscriptions": len(matches), "wakeups": dispatched,
                     "suppressed": suppressed}
