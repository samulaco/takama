"""Turn receipts, loop limits and the outbox of host notices, kept in the store.

A receipt is written before a turn is sent, so a crash never leads to a second turn for the same messages.
Status: reserved -> submitted -> completed | uncertain | refused | released. ``released`` was never sent and
counts nothing.
"""
from __future__ import annotations

import time

from core import messaging

OPEN = ("reserved", "submitted")
FINAL = ("completed", "uncertain", "refused", "released")


class LimitExceeded(Exception):
    """An automatic chain or agent exceeded its turn budget; the work is held, not dropped."""


class Limits:
    def __init__(self, *, max_hop=12, chain_turns=40, agent_turns=20, agent_window=600.0):
        self.max_hop, self.chain_turns = max_hop, chain_turns
        self.agent_turns, self.agent_window = agent_turns, agent_window


class TurnReceipts:
    def __init__(self, store, *, limits=None, clock=time.time):
        self.store, self.limits, self.clock = store, limits or Limits(), clock

    def _table(self, name):
        return self.store.tables.get(name, {})

    def turn(self, turn_id):
        return self._table("turns").get(turn_id)

    def for_event(self, event_id, agent):
        turn_id = self._table("event_turns").get(event_id + ":" + agent)
        return None if turn_id is None else self.turn(turn_id)

    def reserve(self, agent, batch):
        """Reserve one turn for these events, loop limits first. It counts once per chain, however many items."""
        limits, now = self.limits, self.clock()
        recent = [t for t in self._table("agent_turns").get(agent, []) if now - t < limits.agent_window]
        if len(recent) >= limits.agent_turns:
            raise LimitExceeded("agent turn rate limit: " + str(limits.agent_turns) + " per "
                                + str(int(limits.agent_window)) + " s")
        chains = {}
        for item in batch:
            if item["hop"] > limits.max_hop:
                raise LimitExceeded("chain " + item["cause"] + " exceeded hop depth " + str(limits.max_hop))
            if item["cause"] in chains:
                continue
            chain = dict(self._table("chains").get(item["cause"], {"turns": 0}))
            if chain["turns"] >= limits.chain_turns:
                raise LimitExceeded("chain " + item["cause"] + " exceeded " + str(limits.chain_turns) + " turns")
            chain["turns"] += 1
            chains[item["cause"]] = chain
        turn_id = messaging.new_id("trn")
        record = {"id": turn_id, "agent": agent, "events": [i["id"] for i in batch],
                  "causes": sorted(chains), "hop": max(i["hop"] for i in batch),
                  "status": "reserved", "provider_turn": None, "reserved_at": now, "detail": None}
        self.store.commit({"turns": {turn_id: record},
                           "event_turns": {i["id"] + ":" + agent: turn_id for i in batch},
                           "chains": chains, "agent_turns": {agent: recent + [now]}})
        return record

    def grant_headroom(self, agent, chains=()):
        """The owner let a paused team go on: reset its rate window and these chains."""
        changes = {"agent_turns": {agent: []}}
        if chains:
            changes["chains"] = {c: {**self._table("chains").get(c, {}), "turns": 0} for c in chains}
        self.store.commit(changes)

    def submitted(self, turn_id, provider_turn):
        self._update(turn_id, "submitted", provider_turn=provider_turn)

    def finish(self, turn_id, status, detail=None):
        """Close a turn. ``released`` frees its events and gives back its chain turns and its rate slot."""
        if status not in FINAL:
            raise ValueError("unknown final turn status")
        changes = {}
        if status == "released":
            turn = self.turn(turn_id)
            changes["event_turns"] = {e + ":" + turn["agent"]: None for e in turn["events"]}
            changes["chains"] = {c: {**self._table("chains")[c], "turns": self._table("chains")[c]["turns"] - 1}
                                 for c in turn["causes"]}
            times = list(self._table("agent_turns").get(turn["agent"], []))
            if turn.get("reserved_at") in times:
                times.remove(turn["reserved_at"])
                changes["agent_turns"] = {turn["agent"]: times}
        self._update(turn_id, status, detail=detail, extra=changes)

    def _update(self, turn_id, status, *, provider_turn=None, detail=None, extra=None):
        turn = self.turn(turn_id)
        if turn is None:
            raise ValueError("unknown turn")
        if turn["status"] in FINAL:
            raise ValueError("turn already final")
        record = {**turn, "status": status, "updated_at": self.clock()}
        if provider_turn is not None:
            record["provider_turn"] = provider_turn
        if detail is not None:
            record["detail"] = str(detail)[:500]
        self.store.commit({"turns": {turn_id: record}, **(extra or {})})

    def open_turns(self, agent=None):
        return [t for t in self._table("turns").values()
                if t["status"] in OPEN and agent in (None, t["agent"])]

    # -- outbox ------------------------------------------------------------------------------------

    def unsent(self):
        return sorted(self._table("outbox").values(), key=lambda item: item["at"])

    def mark_sent(self, event_id):
        if event_id in self._table("outbox"):
            self.store.commit({"outbox": {event_id: None}})
