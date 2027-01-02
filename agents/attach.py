"""Knows which sessions the owner is attached to, so TAKAMA never wakes one under them.

Two sources: terminals TAKAMA opened, by pid, and the process table, for those the owner opened by hand.
When in doubt it says attached: holding a message is safe, waking ends the owner's terminal.
"""
from __future__ import annotations

import os
import re
import subprocess

# Commands that show a session in a terminal; the group is its id.
PATTERNS = {
    "claude": re.compile(r"(?:^|/)claude\s+attach\s+([0-9a-f]{8})\b"),
    "codex": re.compile(r"(?:^|/)codex\s+resume\s+([0-9a-f-]{36})\b"),
    "hermes": re.compile(r"(?:^|/)hermes\s+(?:-p\s+\S+\s+)?(?:chat\s+)?(?:--resume|-r)\s+(\S+)"),
}


def scan(ps_output):
    """{provider: session ids} from ``ps -axo pid=,command=`` output."""
    found = {name: set() for name in PATTERNS}
    for line in ps_output.splitlines():
        command = line.strip().split(None, 1)[-1] if line.strip() else ""
        for name, pattern in PATTERNS.items():
            match = pattern.search(command)
            if match:
                found[name].add(match.group(1))
    return found


def read_process_table(run=subprocess.run):
    result = run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=10)
    if result.returncode != 0:
        raise OSError("ps failed")
    return result.stdout


ATTACHED_ALL = "__all__"  # the process table could not be read


class AttachWatcher:
    def __init__(self, read=read_process_table, alive=None):
        self.read = read
        self.alive = alive or _pid_alive
        self.opened = {}  # (provider, session) -> pid

    def opened_terminal(self, provider, session, pid):
        self.opened[(provider, session)] = pid

    def attached(self, provider, session):
        """Whether the owner may be attached. An unreadable process table counts as yes."""
        pid = self.opened.get((provider, session))
        if pid is not None:
            if self.alive(pid):
                return True
            del self.opened[(provider, session)]
        try:
            return session in scan(self.read()).get(provider, set())
        except (OSError, subprocess.SubprocessError):
            return True

    def attached_set(self):
        """Every attached (provider, session) from one process table, or ``ATTACHED_ALL`` when it cannot be read."""
        found = set()
        for key, pid in list(self.opened.items()):
            if self.alive(pid):
                found.add(key)
            else:
                del self.opened[key]
        try:
            scanned = scan(self.read())
        except (OSError, subprocess.SubprocessError):
            return ATTACHED_ALL
        found.update((provider, session) for provider, sessions in scanned.items() for session in sessions)
        return found


def _pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
