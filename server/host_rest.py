"""Host, resting: a PM with nothing to do gives its place to others, and wakes from its handoff at the next message."""
from __future__ import annotations

import time
from datetime import datetime, timezone

from agents import context_fill
from agents import resident_home
from core import studio_base
from server import owner_api

IDLE_REST = 60 * 60  # seconds a PM is left alone before it rests
GRACE = 120  # seconds after a handoff in which a line isn't news


def _seconds(at):
    when = datetime.fromisoformat(at)
    return (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp()


class Rests:
    """The part of ``Host`` that rests PMs when nothing is asked of them."""

    def _at_work(self, agent):
        """Whether an agent is in a turn, starting, or being woken."""
        if agent["id"] in self._waking:
            return True
        if agent.get("stopped") or agent.get("failed"):
            return False
        return bool(self.studio.in_turn(agent) or agent.get("first_turn") or not agent.get("session"))

    def _has_nothing_to_do(self, agent):
        """Whether a PM's turn, workers, timers and project's run are done, and the owner isn't looking at it. A worker's
        report does not wake its PM, so the PM stays up while one works."""
        if (agent["role"] != "pm" or resident_home.is_resident(agent) or not agent.get("session") or self._at_work(agent)
                or any(agent.get(k) for k in ("stopped", "failed", "retired", "paused", "held_uncertain", "refresh"))):
            return False
        tables = self.studio.store.tables
        if tables.get("timers", {}).get(agent["id"]) or self.keeper.running(agent["world"]):
            return False
        if self.terms.get(agent["id"]) is not None or owner_api._is_attached(
                self.cached_attached(), agent["provider"], agent["session"]):
            return False
        return not any(a.get("parent") == agent["id"] and self._at_work(a) for a in self.studio.agents().values())

    def _handoff_is_current(self, agent, now):
        """Whether its next session would miss nothing. None: it keeps no handoff file."""
        full = owner_api.handoff_file(self.vault, agent.get("handoff"))
        if full is None:
            return None
        try:
            written = full.stat().st_mtime
        except OSError:
            written = 0
        wrote = owner_api._recent_posts(self.studio).get(agent["id"], [])
        asked = agent.get("idle_ask")
        if asked and (written > asked or now - asked >= context_fill.HANDOFF_WAIT) and not any(t > asked + 900 for t in wrote):
            return True
        return bool(written) and not any(t > written + GRACE for t in wrote)

    def rest_idle(self, now=None):
        """Rest each PM left alone for ``IDLE_REST``, after asking for its handoff when that lags. Called by the loop."""
        now = time.time() if now is None else now
        for agent_id, agent in list(self.studio.agents().items()):
            if not self._has_nothing_to_do(agent):
                continue
            if not agent.get("idle_since"):
                self.studio.update(agent_id, idle_since=studio_base._now_iso())
            elif now - _seconds(agent["idle_since"]) >= IDLE_REST:
                if self._handoff_is_current(agent, now) is not False:
                    self._rest_quietly(agent_id, "it had nothing to do")
                elif not agent.get("idle_ask") or now - agent["idle_ask"] >= IDLE_REST:
                    self.studio.update(agent_id, idle_ask=now)
                    try:
                        self.ask_for_handoff(agent_id, now=now, why="it has had nothing to do for an hour")
                    except (studio_base.ToolError, studio_base.Conflict):
                        pass

    def make_room(self):
        """At the limit of agents at once, rest the PMs left alone longest, so the one who is needed can start."""
        def full():
            return len(self.charter._live(self.studio, waking=self._waking)) >= self.charter.live_agents
        if not full():
            return
        now = time.time()
        idle = [a for a in self.studio.agents().values() if self._has_nothing_to_do(a)
                and self._handoff_is_current(a, now) is not False]
        for agent in sorted(idle, key=lambda a: a.get("idle_since") or ""):
            if self._rest_quietly(agent["id"], "another agent needed its place") and not full():
                return

    def _rest_quietly(self, agent_id, why):
        """Rest one PM, unless a message is on its way to it."""
        lock = self.studio._agent_lock(agent_id)
        if not lock.acquire(blocking=False):
            return False
        try:
            agent = self.studio.agent(agent_id)
            if not self._has_nothing_to_do(agent) or self._stop_agent(agent):
                return False
        finally:
            lock.release()
        self.studio.update(agent_id, rest="idle", handoff_ask=None)
        self.studio.note(agent["name"] + " rests: " + why + ". The next message wakes it from its handoff",
                         agent=agent_id, world=agent.get("world"))
        self._wake_for_mail(agent_id)
        return True
