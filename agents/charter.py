"""Charters: what TAKAMA starts or wakes without a card, within limits the owner approved once.

The rules are data (``charter.json``, which no agent can write) and the host applies them. No card for a PM in an open
project, a worker under its PM, or a project from a template; anything else waits on a card.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from agents import resident_home
from core import owner_settings

DATA = owner_settings.find("charter.json")
RULES = {"pm_in_open_project": "PM in an open project", "worker_under_pm": "worker under its PM",
         "project_from_template": "new project from a template"}


class Charter:
    def __init__(self, path=DATA, *, clock=time.time):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.no_card = set(data.get("no_card") or [])
        self.providers = set(data.get("providers") or [])
        caps = data.get("caps") or {}
        self.live_agents = int(caps.get("live_agents", 8))
        self.live_per_project = int(caps.get("live_per_project", 4))
        self.starts_per_hour = int(caps.get("auto_starts_per_hour", 6))
        self.clock = clock
        self.recent = []  # automatic starts and wakes, for the hourly cap
        self.lock = threading.Lock()

    def allows(self, rule):
        return rule in self.no_card

    @staticmethod
    def _live(studio, world=None, waking=None):
        """Ids that count against the caps: seats not resting or failed, launches on their way, seats being woken."""
        ids = Charter._live_worlds(studio, waking)
        return [a for a, w in ids.items() if world is None or w == world]

    def _this_hour(self):
        """When TAKAMA started something by itself within the last hour, oldest first."""
        with self.lock:
            now = self.clock()
            self.recent = sorted(t for t in self.recent if now - t < 3600)
            return list(self.recent)

    def hourly_limit(self):
        if len(self._this_hour()) >= self.starts_per_hour:
            return "TAKAMA already started " + str(self.starts_per_hour) + " agents by itself in the last hour"
        return None

    def over_limit(self, studio, world=None, *, waking=None, skip_hourly=False):
        """Why another start would pass the owner's limits, or None. The host holds its lock until ``record_start``."""
        if not skip_hourly:
            hourly = self.hourly_limit()
            if hourly:
                return hourly
        if len(self._live(studio, waking=waking)) >= self.live_agents:
            return str(self.live_agents) + " agents are already running"
        if world not in (None, "desk") and len(self._live(studio, world, waking)) >= self.live_per_project:
            return str(self.live_per_project) + " agents are already running in this project"
        return None

    def usage(self, studio, waking=None):
        """What the page shows: ``working`` seats in a turn, ``alive`` seats that count against the caps, per project
        and in all, and the hourly starts with when the next one is free."""
        alive = self._live_worlds(studio, waking)
        busy = {a["id"] for a in list(studio.agents().values()) if studio.in_turn(a) and not (a.get("stopped") or a.get("failed"))}
        worlds = {}
        for agent_id, world in alive.items():
            entry = worlds.setdefault(world or "desk", {"working": 0, "alive": 0,
                                                       "cap": self.live_per_project if world not in (None, "desk")
                                                       else self.live_agents})
            entry["alive"] += 1
            entry["working"] += 1 if agent_id in busy else 0
        recent = self._this_hour()
        due = None
        if len(recent) >= self.starts_per_hour:
            due = datetime.fromtimestamp(recent[len(recent) - self.starts_per_hour] + 3600, timezone.utc).isoformat()
        return {"working": len(busy & set(alive)), "alive": len(alive), "cap": self.live_agents, "per_world": worlds,
                "starts_this_hour": len(recent), "starts_cap": self.starts_per_hour, "next_start_at": due}

    @staticmethod
    def _live_worlds(studio, waking=None):
        """{agent id: world} of everyone who counts against the caps; ``waking`` is agent id -> world."""
        ids = {a["id"]: a.get("world") for a in list(studio.agents().values()) if not (a.get("stopped") or a.get("failed"))}
        for record in studio.store.tables.get("launches", {}).values():
            if record.get("status") == "launching" and record.get("agent"):
                ids.setdefault(record["agent"], record["request"].get("world"))
        for agent_id, agent_world in (waking or {}).items():
            ids.setdefault(agent_id, agent_world)
        return ids

    def record_start(self):
        with self.lock:
            self.recent.append(self.clock())

    def launch_rule(self, studio, request, proposer):
        """The rule that lets this launch start without a card, or None: Koma, a second PM and the rest need one."""
        if request.get("provider") not in self.providers:
            return None
        if request.get("koma") or request.get("koma_requested"):
            return None
        role, world = request.get("role"), request.get("world")
        if role == "pm":
            if not self.allows("pm_in_open_project") or proposer.get("role") != "main":
                return None
            if world in (None, "desk") or world not in studio.store.tables.get("worlds", {}):
                return None
            if any(a["role"] == "pm" and a.get("world") == world and not a.get("failed")
                   for a in list(studio.agents().values())):
                return None
            if any(r.get("status") == "launching" and r["request"].get("role") == "pm"
                   and r["request"].get("world") == world for r in studio.store.tables.get("launches", {}).values()):
                return None
            return "pm_in_open_project"
        if role == "worker":
            if not self.allows("worker_under_pm") or proposer.get("role") != "pm":
                return None
            if proposer.get("stopped") or proposer.get("failed"):
                return None
            return "worker_under_pm"
        return None

    def closed_to(self, studio, agent, *, by_robin=False):
        """Why a message never wakes this resting seat, however many places are free, or None."""
        if agent.get("failed"):
            return "it has failed and needs Robin"
        if agent.get("rest") == "robin" and not by_robin:
            return "Robin stopped it; only a message from Robin wakes it"
        if agent.get("rest") == "pm" and not by_robin:
            return "its PM stopped it; the PM restarts it, or Robin's own message wakes it"
        if agent.get("provider") not in self.providers and not by_robin and not resident_home.alone(agent):
            return "Robin's charter starts this brand only on Robin's own word (paid use); a message from Robin wakes it"
        role, world = agent.get("role"), agent.get("world")
        if role == "pm" and not (by_robin or self.allows("pm_in_open_project")):
            return "a PM's start needs Robin's card"
        if role == "pm" and world not in studio.store.tables.get("worlds", {}):
            return "its project is not open"
        if role == "worker":
            parent = studio.agents().get(agent.get("parent") or "") or {}
            if not (by_robin or self.allows("worker_under_pm")) or parent.get("failed"):
                return "a worker's start needs Robin's card"
        return None

    def may_wake(self, studio, agent, *, by_robin=False, waking=None, owner_action=False):
        """(True, None) if a message may wake this resting seat now, else (False, why): ``closed_to``, then the limits.
        A PM is not held by its project's cap, or it could not rest while its workers run."""
        why = self.closed_to(studio, agent, by_robin=by_robin) or self.over_limit(
            studio, None if agent.get("role") == "pm" else agent.get("world"), waking=waking,
            skip_hourly=by_robin and owner_action)
        return (False, why) if why else (True, None)
