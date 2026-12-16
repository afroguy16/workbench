"""Own only the helper processes started for each Codex delivery."""

import atexit
import os
import signal
import subprocess
import threading

_lock = threading.Lock()
_active = {}


class ProcessBusy(Exception):
    """A delivery to this session is already running."""


def _stop(process):
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=2)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            pass
    except ProcessLookupError:
        pass


def active_sessions():
    with _lock:
        return set(_active)


def _shutdown():
    with _lock:
        groups = list(_active.values())
    for group in groups:
        group.stop()


atexit.register(_shutdown)


class Processes:
    def __init__(self, key, process):
        self.key = key
        self.server = process
        self.children = [process]

    @classmethod
    def start(cls, key, executable, workspace):
        with _lock:
            if key in _active:
                raise ProcessBusy
            server = subprocess.Popen(
                [executable, "app-server"], cwd=workspace,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                start_new_session=True,
            )
            group = cls(key, server)
            _active[key] = group
            return group

    def start_queue(self, args, workspace):
        child = subprocess.Popen(
            args, cwd=workspace, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", start_new_session=True,
        )
        with _lock:
            self.children.append(child)
        return child

    def communicate(self, child, timeout):
        try:
            return child.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            raise TimeoutError from None

    def stop(self):
        with _lock:
            children = list(self.children)
        for child in children:
            _stop(child)

    def close(self):
        self.stop()
        with _lock:
            children = list(self.children)
        for child in children:
            for stream in (child.stdin, child.stdout, child.stderr):
                if stream:
                    try:
                        stream.close()
                    except OSError:
                        pass
        with _lock:
            if _active.get(self.key) is self:
                del _active[self.key]
