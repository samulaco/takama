"""Notices for Claude agents: the host pushes one, the agent's own ``takama_mcp.py --channel`` polls for it.

That server hands each to the running session as a ``notifications/claude/channel`` event, busy or idle.
A notice holds only a thread id and a count. It stays pending until acknowledged, so a reconnect resends it.
"""
from __future__ import annotations

import threading
import time

CONNECTED_WITHIN = 40.0  # seconds since the last poll


class Notices:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._cond = threading.Condition()
        self._pending = {}  # agent id -> [notice]
        self._polled = {}  # agent id -> last poll time
        self._waiting = {}  # agent id -> open long-polls

    def connected(self, agent_id):
        with self._cond:
            if self._waiting.get(agent_id):
                return True
            last = self._polled.get(agent_id)
            return last is not None and self.clock() - last < CONNECTED_WITHIN

    def push(self, agent_id, notice):
        with self._cond:
            self._pending.setdefault(agent_id, []).append(dict(notice))
            self._cond.notify_all()

    def wait(self, agent_id, timeout=25.0):
        """Pending notices, waiting up to ``timeout``. They stay until ``ack``."""
        deadline = self.clock() + max(0.0, min(timeout, 30.0))
        with self._cond:
            self._polled[agent_id] = self.clock()
            self._waiting[agent_id] = self._waiting.get(agent_id, 0) + 1
            try:
                while not self._pending.get(agent_id):
                    left = deadline - self.clock()
                    if left <= 0:
                        break
                    self._cond.wait(left)
                return [dict(n) for n in self._pending.get(agent_id, [])]
            finally:
                self._waiting[agent_id] -= 1
                self._polled[agent_id] = self.clock()

    def ack(self, agent_id, ids):
        ids = set(ids or [])
        with self._cond:
            self._pending[agent_id] = [n for n in self._pending.get(agent_id, []) if n.get("id") not in ids]
            return len(ids)

    def pending(self, agent_id):
        with self._cond:
            return [dict(n) for n in self._pending.get(agent_id, [])]
