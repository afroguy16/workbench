"""Automated tests for the reusable persistent remote browser kit (#103).

Author: Tari (Antigravity Agent) · Driver: Jonathan
Updated 26 Dec 2026 by Seyi (Codex Agent) · Driver: Jonathan: adapted runtime-path assertions for isolated behavior tests.
"""

from __future__ import annotations

import http.server
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import threading
import unittest

KIT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = KIT_DIR.parents[1]
if str(KIT_DIR) not in sys.path:
    sys.path.insert(0, str(KIT_DIR))

import browser_config  # noqa: E402


class RemoteBrowserTests(unittest.TestCase):
    def setUp(self) -> None:
        self.example_env = browser_config.parse_env_file(KIT_DIR / "browser.env.example")

    def test_example_env_validates_with_strict_secret_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pw_file = Path(tmp) / "vnc.password"
            pw_file.write_text("test-only-password\n", encoding="utf-8")
            os.chmod(pw_file, 0o600)
            env = dict(self.example_env)
            env["VNC_PASSWORD_FILE"] = str(pw_file)
            cfg = browser_config.validate_config(env)
            self.assertEqual(cfg.cdp_bind_host, "127.0.0.1")
            self.assertEqual(cfg.novnc_bind_host, "127.0.0.1")
            self.assertEqual(cfg.profile_volume, "workbench_browser_profile")
            self.assertEqual(cfg.profile_dir, "/data/profile")

    def test_rejects_public_wildcard_and_unauthenticated_configs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pw_file = Path(tmp) / "vnc.password"
            pw_file.write_text("test-only-password\n", encoding="utf-8")
            os.chmod(pw_file, 0o600)

            for field in ("CDP_BIND_HOST", "NOVNC_BIND_HOST"):
                for bad_host in ("0.0.0.0", "::", "8.8.8.8", "example.com"):
                    env = dict(self.example_env)
                    env["VNC_PASSWORD_FILE"] = str(pw_file)
                    env[field] = bad_host
                    with self.assertRaises(ValueError):
                        browser_config.validate_config(env)

            for bad_net in ("host", "bridge", "none"):
                env = dict(self.example_env)
                env["VNC_PASSWORD_FILE"] = str(pw_file)
                env["BROWSER_NETWORK"] = bad_net
                with self.assertRaises(ValueError):
                    browser_config.validate_config(env)

            # Loose secret permissions rejected
            os.chmod(pw_file, 0o644)
            env = dict(self.example_env)
            env["VNC_PASSWORD_FILE"] = str(pw_file)
            with self.assertRaises(ValueError):
                browser_config.validate_config(env)

            # Empty secret file rejected
            os.chmod(pw_file, 0o600)
            pw_file.write_text("", encoding="utf-8")
            with self.assertRaises(ValueError):
                browser_config.validate_config(env)

    def test_rejects_invalid_resource_bounds(self) -> None:
        env = dict(self.example_env)
        env["STRICT_SECRET_PERMS"] = "0"
        env["MEMORY_LIMIT"] = "2048m"
        env["MEMORY_SWAP_LIMIT"] = "1024m"
        with self.assertRaises(ValueError):
            browser_config.validate_config(env)

        env = dict(self.example_env)
        env["STRICT_SECRET_PERMS"] = "0"
        env["SHM_SIZE"] = "32m"
        with self.assertRaises(ValueError):
            browser_config.validate_config(env)

    def test_cdp_attach_verifies_private_host_and_rejects_public_host(self) -> None:
        with self.assertRaises(ValueError):
            browser_config.verify_cdp_endpoint("http://0.0.0.0:9222")
        with self.assertRaises(ValueError):
            browser_config.verify_cdp_endpoint("http://8.8.8.8:9222")

        def _mock_get(url: str):
            if url.endswith("/json/version"):
                return 200, {"Browser": "Chrome/130.0.0.0"}
            if url.endswith("/json/list"):
                return 200, [{"type": "page", "title": "Non-sensitive Test Page", "url": "http://127.0.0.1:8080/health"}]
            return 404, {}

        result = browser_config.verify_cdp_endpoint("http://127.0.0.1:9222", http_get=_mock_get)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["page_count"], 1)
        self.assertEqual(result["pages"][0]["title"], "Non-sensitive Test Page")

        # Real loopback TCP HTTP check against 127.0.0.1 ephemeral port
        class _CdpHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path == "/json/version":
                    payload = {"Browser": "Chrome/130.0.0.0"}
                elif self.path == "/json/list":
                    payload = [{"type": "page", "title": "Loopback Test Page", "url": "http://127.0.0.1/test"}]
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                body = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args) -> None:  # noqa: A002
                return

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _CdpHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            host, port = server.server_address
            self.assertEqual(host, "127.0.0.1")
            live = browser_config.verify_cdp_endpoint(f"http://{host}:{port}")
            self.assertEqual(live["status"], "ok")
            self.assertEqual(live["pages"][0]["title"], "Loopback Test Page")
        finally:
            server.shutdown()
            server.server_close()

    def test_profile_persistence_and_container_hardening_hygiene(self) -> None:
        compose = (KIT_DIR / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn('user: "10001:10001"', compose)
        self.assertIn("- ALL", compose)
        self.assertIn("no-new-privileges:true", compose)
        self.assertIn("cpus: ${CPU_LIMIT:-1.0}", compose)
        self.assertIn("mem_limit: ${MEMORY_LIMIT:-1g}", compose)
        self.assertIn("memswap_limit: ${MEMORY_SWAP_LIMIT:-1.5g}", compose)
        self.assertIn('"127.0.0.1:${CDP_PORT:-9222}:9222"', compose)
        self.assertIn('"127.0.0.1:${NOVNC_PORT:-6080}:6080"', compose)
        self.assertIn("BRIDGE_FORWARD: ${BRIDGE_FORWARD:-1}", compose)
        self.assertIn("remote_browser_profile:${BROWSER_PROFILE_DIR:-/data/profile}", compose)
        self.assertIn('com.docker.network.bridge.enable_icc: "false"', compose)

        entrypoint = (KIT_DIR / "entrypoint.sh").read_text(encoding="utf-8")
        self.assertIn("--no-sandbox", entrypoint)
        self.assertIn('--user-data-dir="${PROFILE_DIR}"', entrypoint)
        self.assertIn("--remote-debugging-address=127.0.0.1", entrypoint)
        self.assertIn("--disable-dev-shm-usage", entrypoint)
        self.assertIn('DISPLAY_SOCKET="${DISPLAY_SOCKET_DIR}/X${DISPLAY_NUM#:}"', entrypoint)
        self.assertIn('-S "${DISPLAY_SOCKET}"', entrypoint)
        self.assertIn("socat", entrypoint)
        self.assertIn("INTERNAL_CDP_PORT", entrypoint)
        self.assertIn("INTERNAL_NOVNC_PORT", entrypoint)
        self.assertIn("len(pw) > 8", entrypoint)
        self.assertIn("-localhost", entrypoint)
        self.assertIn('-passwdfile "${RUNTIME_DIR}/vnc.pass"', entrypoint)
        self.assertNotIn("-storepasswd", entrypoint)
        self.assertNotIn("$(tr", entrypoint)

        proc = subprocess.run(["bash", "-n", str(KIT_DIR / "entrypoint.sh")], check=False)
        self.assertEqual(proc.returncode, 0)

        ctl = KIT_DIR / "remote-browser-ctl"
        self.assertTrue(ctl.exists())
        self.assertEqual(subprocess.run(["bash", "-n", str(ctl)], check=False).returncode, 0)
        bad_ctl = subprocess.run(["bash", str(ctl), "invalid"], capture_output=True, text=True, check=False)
        self.assertEqual(bad_ctl.returncode, 2)
        self.assertIn("Unsupported action", bad_ctl.stderr)

    def test_decimal_memory_swap_and_docs_hygiene(self) -> None:
        self.assertEqual(browser_config.parse_size_bytes("1g"), 1024**3)
        self.assertEqual(browser_config.parse_size_bytes("1.5g"), int(1.5 * 1024**3))

    def test_docs_and_skill_hygiene(self) -> None:
        doc = (REPO_ROOT / "docs" / "persistent-remote-browser.md").read_text(encoding="utf-8")
        self.assertNotIn("—", doc)
        self.assertIn("10001:10001", doc)
        self.assertNotIn("root:root", doc)
        self.assertIn("8 characters", doc)
        self.assertIn("2 to 3 open tabs", doc)
        self.assertIn("remote-browser-ctl", doc)
        self.assertIn("0 MB idle RAM", doc)
        env_example = (KIT_DIR / "browser.env.example").read_text(encoding="utf-8")
        self.assertIn("0600 owned by 10001:10001", env_example)
        self.assertIn("8 characters", env_example)
        skill = (REPO_ROOT / "skills" / "persistent-remote-browser" / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill.startswith("---\nname: persistent-remote-browser\n"))
        self.assertIn("../../docs/persistent-remote-browser.md", skill)
        self.assertIn("remote-browser-ctl", skill)


if __name__ == "__main__":
    unittest.main()
