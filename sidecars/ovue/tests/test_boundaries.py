"""Check Ovue's production import graph and access to runtime capabilities."""

import ast
from importlib.util import resolve_name
from pathlib import Path
import unittest


PACKAGE = Path(__file__).resolve().parents[1] / "ovue"

# Direct dependencies, including the modules retained during the migration.
EDGES = {
    "": set(),
    "config": set(),
    "http": {"http.server"},
    "http.auth": set(),
    "http.server": {"http.auth", "config", "delivery.dispatch", "delivery.inbox",
                    "delivery.status", "delivery.antigravity_queue", "messaging.payload", "registry.store",
                    "messaging.models", "messaging.routing", "registration", "scheduler", "traffic_control",
                    "github_event_bridge", "event_subscriptions"},
    "daebox_adapter": {"wakeup_store"},
    "github_event_bridge": {"traffic_control", "wakeup_store"},
    "event_subscriptions": {"messaging.models", "messaging.routing", "registry.identity", "wakeup_store"},
    "registry": set(),
    "registry.identity": set(),
    "registry.store": {"config", "registry.identity"},
    "messaging": set(),
    "messaging.models": set(),
    "messaging.payload": {"registry.identity", "messaging.models", "messaging.routing"},
    "messaging.routing": {"registry.identity", "messaging.models"},
    "messaging.labels": {"registry.identity", "messaging.models", "messaging.routing"},
    "delivery": set(),
    "delivery.dispatch": {"delivery.antigravity_queue", "config", "messaging.labels", "messaging.models", "messaging.routing",
                          "registry.identity", "harnesses.antigravity.agentapi",
                          "harnesses.antigravity.conversations", "harnesses.codex.adapter",
                          "antigravity_remote", "runtime"},
    "delivery.antigravity_queue": {"delivery.queue_store", "harnesses.antigravity.agentapi",
                                   "harnesses.antigravity.conversations", "runtime"},
    "delivery.queue_store": set(),
    "delivery.queue_admin": {"delivery.queue_store"},
    "delivery.inbox": {"config", "registry.identity", "antigravity_remote"},
    "delivery.status": {"config", "registry.identity", "harnesses.antigravity.conversations",
                        "antigravity_remote", "runtime"},
    "harnesses": set(),
    "harnesses.result": set(),
    "harnesses.antigravity": set(),
    "harnesses.antigravity.agentapi": {"harnesses.result"},
    "harnesses.antigravity.conversations": {"config", "runtime"},
    "antigravity_remote": {"harnesses.result"},
    "registration": {"antigravity_remote", "config", "registry.identity"},
    "runtime": {"config", "harnesses.antigravity.agentapi"},
    "scheduler": {"delivery.dispatch", "messaging.models", "messaging.routing", "wakeup_store"},
    "traffic_control": {"delivery.dispatch", "messaging.models", "messaging.routing", "wakeup_store"},
    "wakeup_store": set(),
    "harnesses.codex": set(),
    "harnesses.codex.adapter": {"harnesses.result", "harnesses.codex.process",
                                "harnesses.codex.protocol", "harnesses.codex.queue"},
    "harnesses.codex.process": set(),
    "harnesses.codex.protocol": set(),
    "harnesses.codex.queue": set(),
}


def modules_at(root):
    modules = {}
    for path in root.rglob("*.py"):
        if "tests" in path.relative_to(root).parts or "__pycache__" in path.parts:
            continue
        parts = path.relative_to(root).with_suffix("").parts
        name = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
        modules[name] = path
    return modules


def dependencies(name, source, modules):
    """Resolve absolute and relative imports, including imports of sibling modules."""
    package = "ovue" + ("." + name if name else "")
    if name and modules[name].name != "__init__.py":
        package = package.rpartition(".")[0]
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = (resolve_name("." * node.level + (node.module or ""), package)
                    if node.level else node.module or "")
            names = []
            for alias in node.names:
                candidate = base + "." + alias.name
                # A symbol imported from a module depends on that module.
                relative = candidate.removeprefix("ovue.")
                names.append(candidate if relative in modules else base)
        else:
            continue
        for imported in names:
            if imported == "ovue":
                raise ValueError(f"{name}: import from an explicit Ovue module")
            if imported.startswith("ovue."):
                target = imported.removeprefix("ovue.")
                if target not in modules:
                    raise ValueError(f"{name}: unknown module {target}")
                if target != name:
                    found.add(target)
    return found


def check_graph(graph, allowed):
    for name, targets in graph.items():
        if name not in allowed:
            raise ValueError(f"Unknown module {name}")
        unexpected = targets - allowed[name]
        if unexpected:
            raise ValueError(f"{name}: forbidden dependencies {sorted(unexpected)}")
    visiting, visited = set(), set()

    def visit(name):
        if name in visiting:
            raise ValueError(f"Dependency cycle at {name}")
        if name in visited:
            return
        visiting.add(name)
        for target in graph.get(name, ()):
            visit(target)
        visiting.remove(name)
        visited.add(name)

    for name in graph:
        visit(name)


# Limit side effects to the modules that own them. This is a static architecture
# check, not a security sandbox. Review indirect calls when adding capabilities.
CAPABILITIES = {
    "file": {"registry.store", "harnesses.antigravity.conversations", "delivery.queue_store",
             "antigravity_remote", "runtime", "registration", "scheduler", "traffic_control",
             "github_event_bridge", "event_subscriptions", "daebox_adapter", "wakeup_store"},
    "environment": {"config", "harnesses.antigravity.agentapi", "registration", "runtime"},
    "process": {"harnesses.antigravity.agentapi", "harnesses.codex.process", "registration"},
    "path": {"delivery.queue_store", "config", "registry.store", "harnesses.antigravity.conversations",
             "harnesses.codex.adapter", "antigravity_remote", "runtime", "registration", "scheduler",
             "traffic_control", "github_event_bridge", "event_subscriptions", "daebox_adapter", "wakeup_store"},
    "storage": {"delivery.queue_store", "antigravity_remote"},
    "network": {"harnesses.antigravity.conversations", "http.server", "runtime", "daebox_adapter"},
}
LEGACY_FS_MODULES = {
    "antigravity_remote", "runtime", "registration", "scheduler", "traffic_control",
    "github_event_bridge", "event_subscriptions", "daebox_adapter", "wakeup_store",
}


def capability_errors(name, source):
    tree = ast.parse(source)
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for item in node.names:
                aliases[item.asname or item.name.split(".")[0]] = (
                    item.name if item.asname else item.name.split(".")[0]
                )
        elif isinstance(node, ast.ImportFrom) and not node.level:
            for item in node.names:
                aliases[item.asname or item.name] = (node.module or "") + "." + item.name

    def qualified(node):
        if isinstance(node, ast.Name):
            return aliases.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            return qualified(node.value) + "." + node.attr
        return ""

    errors = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)) and not getattr(node, "level", 0):
            imported = ([item.name for item in node.names] if isinstance(node, ast.Import)
                        else [(node.module or "") + "." + item.name for item in node.names])
            for symbol in imported:
                cap = None
                if symbol in {"subprocess", "multiprocessing", "asyncio.subprocess"} or symbol.startswith((
                    "subprocess.", "multiprocessing.", "asyncio.subprocess.", "asyncio.create_subprocess_",
                    "concurrent.futures.ProcessPoolExecutor",
                )):
                    cap = "process"
                elif symbol.startswith(("urllib.request", "socket", "http.client", "http.server")):
                    cap = "network"
                elif symbol == "os.environ" or symbol == "os.getenv":
                    cap = "environment"
                elif symbol in {"os.open", "io.open", "builtins.open", "os.listdir", "os.scandir", "os.walk"}:
                    cap = "file"
                elif symbol in {"sqlite3", "fcntl"} or symbol.startswith(("sqlite3.", "fcntl.")):
                    cap = "storage"
                elif symbol.startswith(("shutil", "tempfile", "glob")):
                    if name not in LEGACY_FS_MODULES:
                        errors.append(f"{name}: filesystem import via {symbol}")
                elif symbol.startswith("pathlib"):
                    cap = "path"
                if cap and name not in CAPABILITIES[cap]:
                    errors.append(f"{name}: {cap} import via {symbol}")
        if isinstance(node, ast.Call):
            symbol = qualified(node.func)
            if symbol in {"__import__", "eval", "exec", "importlib.import_module"}:
                errors.append(f"{name}: dynamic execution {symbol}")
            if symbol in {"os.remove", "os.unlink", "os.mkdir", "os.makedirs", "os.rename", "os.replace"} or symbol.endswith(
                (".write_text", ".write_bytes", ".unlink", ".mkdir", ".rmdir", ".rename")
            ):
                if name not in LEGACY_FS_MODULES and name != "delivery.queue_store":
                    errors.append(f"{name}: filesystem mutation {symbol}")
            if symbol in {"open", "builtins.open", "io.open", "os.open"} or symbol.endswith(".open"):
                mode = next((kw.value for kw in node.keywords if kw.arg == "mode"), None)
                if mode is None and len(node.args) > 1:
                    mode = node.args[1]
                if isinstance(mode, ast.Constant) and isinstance(mode.value, str) and any(
                    flag in mode.value for flag in "wax+"
                ):
                    if name not in LEGACY_FS_MODULES:
                        errors.append(f"{name}: file write via {symbol}")
            cap = None
            if symbol in {"open", "builtins.open", "os.open", "io.open"} or symbol.endswith(
                (".open", ".read_text", ".read_bytes", ".write_text", ".write_bytes")
            ):
                cap = "file"
            elif symbol.startswith((
                "subprocess.", "multiprocessing.", "asyncio.subprocess.", "asyncio.create_subprocess_",
                "concurrent.futures.ProcessPoolExecutor", "pty.",
                "os.kill", "os.spawn", "os.exec", "os.fork", "os.posix_spawn",
            )) or symbol in {"os.system", "os.popen"}:
                cap = "process"
            elif symbol in {"os.getenv", "os.environ.get"}:
                cap = "environment"
            elif symbol in {"os.listdir", "os.scandir", "os.walk"}:
                cap = "file"
            elif symbol.startswith(("os.path.", "os.stat", "os.lstat", "os.fstat")) or symbol in {
                "pathlib.Path", "Path", "os.path.abspath"
            }:
                cap = "path"
            elif symbol.startswith(("sqlite3.", "fcntl.")):
                cap = "storage"
            elif symbol.startswith(("urllib.request.", "socket.", "http.client.")) or symbol in {
                "http.server.HTTPServer", "http.server.ThreadingHTTPServer"
            }:
                cap = "network"
            if cap and name not in CAPABILITIES[cap]:
                errors.append(f"{name}: {cap} access via {symbol}")
        elif isinstance(node, ast.Attribute) and qualified(node) == "os.environ":
            if name not in CAPABILITIES["environment"]:
                errors.append(f"{name}: environment access via os.environ")
        elif isinstance(node, ast.Subscript) and qualified(node.value) == "os.environ":
            if name not in CAPABILITIES["environment"]:
                errors.append(f"{name}: environment access via os.environ subscript")
        elif isinstance(node, ast.ClassDef):
            for base in node.bases:
                if qualified(base) == "http.server.ThreadingHTTPServer" and name not in CAPABILITIES["network"]:
                    errors.append(f"{name}: HTTP server outside HTTP package")
    return errors


class BoundaryTests(unittest.TestCase):
    def test_production_dependencies(self):
        modules = modules_at(PACKAGE)
        graph = {
            name: dependencies(name, path.read_text(encoding="utf-8"), modules)
            for name, path in modules.items()
        }
        check_graph(graph, EDGES)

    def test_capabilities(self):
        for name, path in modules_at(PACKAGE).items():
            with self.subTest(module=name):
                self.assertEqual(capability_errors(name, path.read_text(encoding="utf-8")), [])

    def test_guard_rejects_forbidden_edges_and_cycles(self):
        with self.assertRaisesRegex(ValueError, "forbidden"):
            check_graph({"a": {"b"}}, {"a": set(), "b": set()})
        with self.assertRaisesRegex(ValueError, "cycle"):
            check_graph({"a": {"b"}, "b": {"a"}}, {"a": {"b"}, "b": {"a"}})

    def test_guard_rejects_relative_edges_and_capabilities(self):
        modules = {"messaging": None, "messaging.payload": Path("payload.py"),
                   "registry": None, "registry.identity": None}
        self.assertEqual(
            dependencies("messaging.payload", "from ..registry import identity", modules),
            {"registry.identity"},
        )
        self.assertTrue(capability_errors("messaging.payload", "import subprocess as s\ns.run([])"))
        self.assertTrue(capability_errors("messaging.payload", "import os\nos.fork()"))
        self.assertTrue(capability_errors("messaging.payload", "from os import posix_spawn\nposix_spawn('/bin/true', ['true'], {})"))
        self.assertTrue(capability_errors("messaging.payload", "import multiprocessing\nmultiprocessing.Process(target=print).start()"))
        self.assertTrue(capability_errors("messaging.payload", "from multiprocessing import Process as P\nP(target=print).start()"))
        self.assertTrue(capability_errors("messaging.payload", "import asyncio\nasyncio.create_subprocess_exec('true')"))
        self.assertTrue(capability_errors("messaging.payload", "from asyncio import create_subprocess_shell\ncreate_subprocess_shell('true')"))
        self.assertTrue(capability_errors("messaging.payload", "import concurrent.futures\nconcurrent.futures.ProcessPoolExecutor().submit(print)"))
        self.assertTrue(capability_errors("messaging.payload", "from concurrent.futures import ProcessPoolExecutor as PPE\nPPE().submit(print)"))
        self.assertTrue(capability_errors("messaging.payload", "open('file')"))
        self.assertTrue(capability_errors("messaging.payload", "from pathlib import Path\nPath('file').open()"))
        self.assertTrue(capability_errors("messaging.payload", "from os import environ as env\nenv['OVUE_SECRET']"))
        self.assertTrue(capability_errors("messaging.payload", "__import__('os')"))
        self.assertTrue(capability_errors("messaging.payload", "import subprocess"))
        self.assertTrue(capability_errors("messaging.payload", "from os import environ"))
        self.assertTrue(capability_errors("messaging.payload", "from pathlib import Path"))
        self.assertTrue(capability_errors("messaging.payload", "from urllib.request import urlopen"))
        self.assertTrue(capability_errors("registry.store", "open('file', 'w')"))
        self.assertTrue(capability_errors("harnesses.codex.adapter", "import os; os.listdir('/')"))
        self.assertTrue(capability_errors("registry.store", "import os; os.unlink('file')"))
        self.assertTrue(capability_errors("messaging.payload", "import sqlite3"))


if __name__ == "__main__":
    unittest.main()
