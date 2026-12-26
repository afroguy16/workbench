"""Private, per-session Antigravity connection records.

Only a session's own tool environment may publish its current CLI connection.
Records are read afresh so a later registration replaces a stale connection.
"""

from dataclasses import dataclass, field
import errno
import json
import ipaddress
import os
from pathlib import Path
import re
import socket
import stat
import tempfile
import urllib.error
import urllib.parse
import urllib.request

UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


class RuntimeUnavailable(ValueError):
    """A safe, credential-free runtime failure."""


@dataclass(frozen=True)
class Connection:
    address: str
    token: str = field(repr=False)
    brain_dir: str
    executable: str = "agentapi"
    cli: bool = False

    def __post_init__(self):
        if self.address or self.cli:
            object.__setattr__(self, "address", _pin_loopback(self.address, self.cli))


def _format_address(host, port):
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def local_address(value: str) -> str:
    """Validate the configured CLI endpoint without resolving its hostname."""
    try:
        if not isinstance(value, str) or any(c.isspace() for c in value):
            raise ValueError
        parts = urllib.parse.urlsplit("//" + value)
        if (parts.username or parts.password or parts.path or parts.query or parts.fragment
                or parts.hostname not in ("localhost", "127.0.0.1", "::1")
                or not parts.port or not 1 <= parts.port <= 65535):
            raise ValueError
        return _format_address(parts.hostname, parts.port)
    except (ValueError, TypeError):
        raise RuntimeUnavailable("Invalid local Antigravity connection") from None


def hub_address(value: str) -> str:
    """Validate a configured Hub loopback without resolving its hostname."""
    try:
        if not isinstance(value, str) or any(c.isspace() for c in value):
            raise ValueError
        parts = urllib.parse.urlsplit("//" + value)
        if (parts.username or parts.password or parts.path or parts.query or parts.fragment
                or not parts.port or not 1 <= parts.port <= 65535):
            raise ValueError
        if parts.hostname is None or "%" in parts.hostname:
            raise ValueError
        if parts.hostname != "localhost" and not ipaddress.ip_address(parts.hostname).is_loopback:
            raise ValueError
        return _format_address(parts.hostname, parts.port)
    except (ValueError, TypeError):
        raise RuntimeUnavailable("Invalid Hub Antigravity connection") from None


def _pin_loopback(value: str, cli: bool) -> str:
    """Bind lookup and delivery to one numeric loopback address."""
    address = local_address(value) if cli else hub_address(value)
    parts = urllib.parse.urlsplit("//" + address)
    if parts.hostname != "localhost":
        return address
    try:
        answers = socket.getaddrinfo("localhost", parts.port, type=socket.SOCK_STREAM,
                                     proto=socket.IPPROTO_TCP)
        candidates = []
        for family, _, _, _, sockaddr in answers:
            host = ipaddress.ip_address(sockaddr[0])
            if (family not in (socket.AF_INET, socket.AF_INET6)
                    or host.version != (4 if family == socket.AF_INET else 6)
                    or not host.is_loopback or "%" in str(host)
                    or (family == socket.AF_INET6 and len(sockaddr) > 3 and sockaddr[3])
                    or (cli and str(host) not in ("127.0.0.1", "::1"))):
                raise ValueError
            candidate = (family, str(host))
            if candidate not in candidates:
                candidates.append(candidate)
        if not candidates:
            raise ValueError
        if len(candidates) == 1:
            return _format_address(candidates[0][1], parts.port)
        # A listener may be bound to only one address family. Probe every
        # validated address without credentials. Different processes may
        # accept the same port on IPv4 and IPv6.
        reachable = []
        for family, host in candidates:
            endpoint = (host, parts.port, 0, 0) if family == socket.AF_INET6 else (host, parts.port)
            try:
                with socket.socket(family, socket.SOCK_STREAM, socket.IPPROTO_TCP) as sock:
                    sock.settimeout(0.5)
                    sock.connect(endpoint)
                reachable.append(host)
            except OSError as exc:
                if exc.errno in (errno.ECONNREFUSED, errno.EAFNOSUPPORT,
                                 errno.EADDRNOTAVAIL, errno.ENETUNREACH):
                    continue
                raise
        if len(reachable) > 1:
            raise RuntimeUnavailable("Ambiguous Antigravity localhost; configure a numeric loopback address")
        if reachable:
            return _format_address(reachable[0], parts.port)
        raise ValueError
    except RuntimeUnavailable:
        raise
    except (OSError, ValueError, TypeError, IndexError):
        raise RuntimeUnavailable("Antigravity localhost did not resolve to an available safe loopback") from None


def _private_directory(directory: Path, create: bool = False) -> None:
    try:
        if create:
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077):
            raise RuntimeUnavailable("Antigravity runtime directory must be private and owned by the current user")
    except OSError:
        raise RuntimeUnavailable("Antigravity runtime directory is unavailable") from None


def _record_path(directory: str, cid: str) -> Path:
    if not isinstance(cid, str) or not UUID.fullmatch(cid):
        raise RuntimeUnavailable("CLI runtime registration requires a conversation UUID")
    return Path(directory) / (cid.lower() + ".json")


def _token(value) -> str:
    if not isinstance(value, str) or not value or len(value) > 4096 or any(c.isspace() for c in value):
        raise RuntimeUnavailable("Invalid local Antigravity connection")
    return value


def read_record(directory: str, cid: str):
    """Return None only when no CLI record exists. Invalid records fail closed."""
    if not isinstance(cid, str) or not UUID.fullmatch(cid):
        return None
    path = _record_path(directory, cid)
    if not path.parent.exists():
        return None
    _private_directory(path.parent)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    except OSError:
        raise RuntimeUnavailable("CLI runtime registration is unavailable") from None
    try:
        with os.fdopen(fd, "r", encoding="utf-8") as fh:
            info = os.fstat(fh.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o077 or info.st_size > 16384):
                raise RuntimeUnavailable("CLI runtime registration must be a private user-owned file")
            data = json.load(fh)
        if not isinstance(data, dict) or data.get("conversation_id") != cid.lower():
            raise ValueError
        return local_address(data["address"]), _token(data["token"])
    except (OSError, ValueError, KeyError, TypeError):
        raise RuntimeUnavailable("CLI runtime registration is invalid") from None


def write_record(directory: str, cid: str, address: str, token: str) -> None:
    path = _record_path(directory, cid)
    address, token = local_address(address), _token(token)
    _private_directory(path.parent, create=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as fh:
            temporary = Path(fh.name)
            os.fchmod(fh.fileno(), 0o600)
            json.dump({"conversation_id": cid.lower(), "address": address, "token": token}, fh)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temporary, path)
    except OSError:
        raise RuntimeUnavailable("Could not save CLI runtime registration") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _declared_runtime(cid: str, roster_path: str):
    """Read the identity's runtime marker so a missing CLI record cannot use Hub."""
    try:
        roster = json.loads(Path(roster_path).read_text(encoding="utf-8"))
        matches = [a for a in roster["agents"] if isinstance(a, dict)
                   and str(a.get("conversation_id") or a.get("session_id") or "").lower() == cid.lower()]
        if len(matches) > 1:
            raise RuntimeUnavailable("Ambiguous Antigravity runtime identity")
        marker = matches[0].get("antigravity_runtime") if matches else None
        if marker not in (None, "hub", "cli"):
            raise RuntimeUnavailable("Invalid Antigravity runtime identity")
        return marker
    except (OSError, ValueError, TypeError, KeyError):
        raise RuntimeUnavailable("Antigravity runtime identity is unavailable") from None


def resolve(cid: str, config) -> Connection:
    marker = _declared_runtime(cid, config.roster_path)
    record = read_record(config.runtime_dir, cid)
    if record is None:
        if marker == "cli":
            raise RuntimeUnavailable("CLI runtime registration is missing; recover the session identity")
        return Connection(config.ls_address, config.csrf_token, config.brain_dir)
    if marker == "hub":
        raise RuntimeUnavailable("CLI runtime registration conflicts with the Hub identity")
    address, token = record
    return Connection(address, token, str(Path(config.cli_home) / "brain"),
                      str(Path(config.cli_home) / "bin" / "agentapi"), True)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def conversation_meta(cid: str, connection: Connection):
    if not connection.address or not connection.token:
        raise RuntimeUnavailable("Antigravity language server is not configured")
    try:
        if connection.cli:
            # The CLI daemon exposes metadata through agentapi, not the Hub
            # ConversationService endpoint.
            from .harnesses.antigravity import agentapi

            lookup = agentapi.get_conversation_metadata(cid, connection)
            if not lookup.ok or lookup.metadata is None:
                raise RuntimeUnavailable(
                    "Antigravity conversation lookup failed; check the session and refresh its runtime registration"
                )
            data = lookup.metadata
        else:
            address = hub_address(connection.address)
            request = urllib.request.Request(
                f"http://{address}/product.v1.ConversationService/GetConversation",
                data=json.dumps({"conversationId": cid}).encode(),
                method="POST",
                headers={"Content-Type": "application/json", "Connect-Protocol-Version": "1",
                         "x-antigravity-csrf-token": _token(connection.token)},
            )
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
            with opener.open(request, timeout=5) as response:
                data = json.loads(response.read(1024 * 1024).decode("utf-8"))
        conversation = data.get("conversation", data)
        if not isinstance(conversation, dict) or not conversation:
            raise ValueError
        actual = conversation.get("conversationId") or conversation.get("id")
        if actual is not None and str(actual).lower() != cid.lower():
            raise ValueError
        return data
    except RuntimeUnavailable:
        raise
    except (OSError, ValueError, TypeError, AttributeError, urllib.error.URLError):
        raise RuntimeUnavailable("Antigravity conversation lookup failed; check the session and refresh its runtime registration") from None
