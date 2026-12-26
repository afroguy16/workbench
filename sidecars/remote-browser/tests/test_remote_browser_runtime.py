"""Behavior-level remote-browser runtime regressions.

Author: Seyi (Codex Agent) · Driver: Jonathan
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import socket
import subprocess
import tempfile
import time
import unittest

KIT_DIR = Path(__file__).resolve().parents[1]


class RemoteBrowserRuntimeTests(unittest.TestCase):
    @staticmethod
    def free_port() -> int:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]

    @staticmethod
    def request(port: int) -> bytes:
        with socket.create_connection(("127.0.0.1", port), timeout=1) as sock:
            sock.sendall(b"GET / HTTP/1.0\r\nHost: localhost\r\n\r\n")
            return sock.recv(65536).split(b"\r\n\r\n", 1)[-1]

    def wait_http(self, port: int, marker: bytes) -> None:
        until = time.monotonic() + 5
        while time.monotonic() < until:
            try:
                if marker in self.request(port):
                    return
            except OSError:
                time.sleep(0.05)
        self.fail(f"loopback port {port} did not forward to its test backend")

    def test_xvfb_socket_ready_before_vnc_and_bridge_reaches_loopback_backends(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            display_dir = root / "display"
            display_dir.mkdir()
            runtime_dir = root / "runtime"
            events = root / "events"
            password = root / "password"
            password.write_text("testpass\n", encoding="utf-8")
            server = root / "server.py"
            server.write_text(r'''import http.server, re, socket, socketserver, sys
mode = sys.argv[1]
if mode == "forward":
    listen = int(re.search(r"TCP-LISTEN:(\d+)", sys.argv[2]).group(1))
    target = int(re.search(r"TCP:127\.0\.0\.1:(\d+)", sys.argv[3]).group(1))
    class Proxy(socketserver.BaseRequestHandler):
        def handle(self):
            with socket.create_connection(("127.0.0.1", target)) as remote:
                data = self.request.recv(65536)
                if data: remote.sendall(data)
                reply = remote.recv(65536)
                if reply: self.request.sendall(reply)
    class Server(socketserver.ThreadingTCPServer): allow_reuse_address = True
    Server(("0.0.0.0", listen), Proxy).serve_forever()
else:
    port = int(sys.argv[2])
    marker = b"NOVNC-TEST" if mode == "web" else b"CDP-TEST"
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.send_header("Content-Length", str(len(marker))); self.end_headers(); self.wfile.write(marker)
        def log_message(self, *args): pass
    http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
''', encoding="utf-8")

            def executable(name: str, body: str) -> None:
                path = bin_dir / name
                path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
                path.chmod(0o755)

            executable("Xvfb", f"python3 -c 'import socket,time; s=socket.socket(socket.AF_UNIX); s.bind(\"{display_dir}/X99\"); time.sleep(20)' & wait")
            executable("x11vnc", f"test -S {shlex.quote(str(display_dir / 'X99'))} || exit 9; echo ready >> {shlex.quote(str(events))}; sleep 20")
            web_internal, cdp_internal = self.free_port(), self.free_port()
            web_host, cdp_host = self.free_port(), self.free_port()
            executable("websockify", f"exec python3 {shlex.quote(str(server))} web {web_internal}")
            executable("socat", f"exec python3 {shlex.quote(str(server))} forward \"$1\" \"$2\"")
            executable("chromium", f"exec python3 {shlex.quote(str(server))} cdp {cdp_internal}")

            env = {
                **os.environ,
                "PATH": f"{bin_dir}:/usr/bin:/bin",
                "BROWSER_PROFILE_DIR": str(root / "profile"),
                "VNC_PASSWORD_FILE": str(password),
                "DISPLAY_SOCKET_DIR": str(display_dir),
                "RUNTIME_DIR": str(runtime_dir),
                "CDP_PORT": str(cdp_host),
                "INTERNAL_CDP_PORT": str(cdp_internal),
                "NOVNC_PORT": str(web_host),
                "INTERNAL_NOVNC_PORT": str(web_internal),
                "BRIDGE_FORWARD": "1",
            }
            proc = subprocess.Popen(["bash", str(KIT_DIR / "entrypoint.sh")], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            try:
                self.wait_http(cdp_host, b"CDP-TEST")
                self.wait_http(web_host, b"NOVNC-TEST")
                self.assertEqual(events.read_text(encoding="utf-8").strip(), "ready")
                # Host-facing access is explicitly through 127.0.0.1 in the Compose mapping.
                compose = (KIT_DIR / "docker-compose.yml").read_text(encoding="utf-8")
                self.assertIn(f'"127.0.0.1:${{CDP_PORT:-9222}}:9222"', compose)
                self.assertIn(f'"127.0.0.1:${{NOVNC_PORT:-6080}}:6080"', compose)
            finally:
                try:
                    os.killpg(proc.pid, 15)
                except ProcessLookupError:
                    pass
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, 9)
                    proc.wait(timeout=2)

    def test_remote_browser_ctl_uses_fixed_paths_and_allowlists_actions(self) -> None:
        ctl = KIT_DIR / "remote-browser-ctl"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "root-controlled"
            root.mkdir()
            (root / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
            (root / "browser.env").write_text("TEST=1\n", encoding="utf-8")
            trace = Path(temp) / "args"
            docker = Path(temp) / "docker"
            docker.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> {shlex.quote(str(trace))}\n", encoding="utf-8")
            docker.chmod(0o755)
            other = Path(temp) / "caller-owned"
            other.mkdir()
            (other / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
            env = {**os.environ, "REMOTE_BROWSER_TEST_ROOT": str(root), "REMOTE_BROWSER_TEST_DOCKER_BIN": str(docker), "REMOTE_BROWSER_COMPOSE_DIR": str(other), "REMOTE_BROWSER_ENV_FILE": str(other / "docker-compose.yml")}

            for action, expected in (("start", "up -d remote-browser"), ("stop", "stop remote-browser"), ("status", "ps remote-browser")):
                result = subprocess.run(["bash", str(ctl), action], env=env, capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, 0, result.stderr)
                called = trace.read_text(encoding="utf-8").splitlines()[-1]
                self.assertIn(f"--project-directory {root}", called)
                self.assertIn(f"--env-file {root / 'browser.env'}", called)
                self.assertIn(f"-f {root / 'docker-compose.yml'}", called)
                self.assertIn(expected, called)
                self.assertNotIn(str(other), called)

            previous = len(trace.read_text(encoding="utf-8").splitlines())
            result = subprocess.run(["bash", str(ctl), "logs"], env=env, capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 2)
            self.assertIn("Unsupported action", result.stderr)
            self.assertEqual(len(trace.read_text(encoding="utf-8").splitlines()), previous)

    def test_resolved_compose_publishes_only_on_host_loopback(self) -> None:
        result = subprocess.run(
            [
                "docker", "compose", "--env-file", str(KIT_DIR / "browser.env.example"),
                "-f", str(KIT_DIR / "docker-compose.yml"), "config", "--format", "json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        config = json.loads(result.stdout)
        service = config["services"]["remote-browser"]
        self.assertNotEqual(service.get("network_mode"), "host")
        self.assertEqual([port["host_ip"] for port in service["ports"]], ["127.0.0.1", "127.0.0.1"])


if __name__ == "__main__":
    unittest.main()
