"""A synchronous face on the NATS transport, run on one event loop thread of its own.

Works with ``bus.NatsTransport`` and ``transport_fake.FakeTransport``. Waiting messages live only in the transport.
"""
from __future__ import annotations

import asyncio
import threading


class Mailroom:
    def __init__(self, make_transport):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, name="takama-bus", daemon=True)
        self.thread.start()
        self.transport = self._run(make_transport())
        self.inboxes = {}

    def _run(self, coro, timeout=30):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    def publish(self, item):
        return self._run(self.transport.publish(item))

    def _inbox(self, agent_id):
        if agent_id not in self.inboxes:
            self.inboxes[agent_id] = self._run(self.transport.open_inbox(agent_id))
        return self.inboxes[agent_id]

    def take(self, agent_id, maximum=20, timeout=0.05):
        """Deliveries waiting for ``agent_id``. Each must later be acked or held."""
        return self._run(self._inbox(agent_id).fetch(maximum, timeout), timeout=timeout + 30)

    def ack(self, deliveries):
        for delivery in deliveries:
            self._run(delivery.ack())

    def hold(self, deliveries, delay=5.0):
        for delivery in deliveries:
            self._run(delivery.nak(delay))

    def close(self):
        try:
            self._run(self.transport.close())
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)
            self.thread.join(timeout=5)
            if not self.thread.is_alive():
                self.loop.close()
