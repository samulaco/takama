"""An in-memory stand-in for the NATS inbox transport, for tests only.

As the real one: one inbox per agent, an event published once, explicit ack, redelivery, and a refusal when full.
"""
from __future__ import annotations

import asyncio
import collections
import time

from core import messaging


class FakeDelivery:
    def __init__(self, inbox, seq, item):
        self._inbox, self.seq, self.envelope = inbox, seq, item

    async def ack(self):
        self._inbox.inflight.pop(self.seq, None)

    async def nak(self, delay=None):
        entry = self._inbox.inflight.pop(self.seq, None)
        if entry is not None:
            self._inbox.pending.appendleft(entry)
            await self._inbox.notify()


class FakeInbox:
    def __init__(self, agent_id):
        self.agent_id = agent_id
        self.pending = collections.deque()  # (seq, item)
        self.inflight = {}  # seq -> (seq, item)
        self.cond = asyncio.Condition()

    async def notify(self):
        async with self.cond:
            self.cond.notify_all()

    def _take(self):
        seq, item = self.pending.popleft()
        self.inflight[seq] = (seq, item)
        return FakeDelivery(self, seq, item)

    async def fetch(self, maximum, timeout):
        async with self.cond:
            if not self.pending:
                try:
                    await asyncio.wait_for(self.cond.wait_for(lambda: bool(self.pending)), timeout)
                except asyncio.TimeoutError:
                    return []
            out = []
            while self.pending and len(out) < maximum:
                out.append(self._take())
            return out


class FakeTransport:
    def __init__(self, *, capacity=10000, dedup_window=3600.0, clock=time.monotonic):
        self.capacity, self.dedup_window, self.clock = capacity, dedup_window, clock
        self.inboxes = {}
        self.seen = {}
        self.seq = 0
        self.down = False
        self.published = []

    def _inbox(self, agent_id):
        if agent_id not in self.inboxes:
            self.inboxes[agent_id] = FakeInbox(agent_id)
        return self.inboxes[agent_id]

    async def open_inbox(self, agent_id):
        """Check the id as NATS does, and bind to the loop that runs now."""
        messaging.subject("ins_faketest", agent_id)
        inbox = self._inbox(agent_id)
        inbox.cond = asyncio.Condition()
        return inbox

    async def publish(self, item):
        if self.down:
            raise messaging.TransportDown("broker unavailable")
        messaging.encode(item)
        now = self.clock()
        self.seen = {k: t for k, t in self.seen.items() if now - t[1] < self.dedup_window}
        if item["id"] in self.seen:
            return {"seq": self.seen[item["id"]][0], "duplicate": True}
        if sum(len(i.pending) + len(i.inflight) for i in self.inboxes.values()) >= self.capacity:
            raise messaging.Backpressure("inbox stream full")
        self.seq += 1
        self.seen[item["id"]] = (self.seq, now)
        inbox = self._inbox(item["to"])
        inbox.pending.append((self.seq, dict(item)))
        self.published.append(dict(item))
        await inbox.notify()
        return {"seq": self.seq, "duplicate": False}

    async def close(self):
        pass
