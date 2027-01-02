"""The mailroom against a real local nats-server; skipped without nats-py and the nats-server binary.

The server is the test's own, with a temporary home and a free loopback port: never a running studio's bus.
"""
import json
import os
import tempfile
import unittest
import urllib.request
from pathlib import Path

from core import messaging

try:
    import nats  # noqa: F401
    from core import bus
    from core import mailroom
    HAVE_CLIENT = True
except ImportError:
    HAVE_CLIENT = False

BINARY = Path(os.environ.get("TAKAMA_NATS_BIN",
                             Path.home() / "Library/Application Support/TAKAMA/nats/bin/nats-server"))


@unittest.skipUnless(HAVE_CLIENT and BINARY.is_file(), "nats-py or nats-server not available")
class LiveBus(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        home = Path(self.tmp.name) / "nats"
        port = bus.free_port()
        bus.write_config(home, port)
        self.server = bus.NatsServer(home=home, port=port, binary=BINARY)
        self.server.start()
        user, password = bus.read_credentials(home)
        self.mail = mailroom.Mailroom(lambda: bus.NatsTransport.connect(self.server.url, user, password,
                                                                        "ins_livetest", ack_wait=5))

    def tearDown(self):
        self.mail.close()
        self.server.stop()
        self.tmp.cleanup()

    def test_publish_take_hold_ack_and_dedup(self):
        item = messaging.envelope("message", "agt_worker", "agt_peerx", body="entry evt_abcd", thread=None)
        self.assertFalse(self.mail.publish(item).get("duplicate"))
        self.assertTrue(self.mail.publish(dict(item)).get("duplicate"), "broker dedups by event id")
        first = self.mail.take("agt_worker", timeout=2)
        self.assertEqual([d.envelope["id"] for d in first], [item["id"]])
        self.mail.hold(first, delay=0.1)
        again = self.mail.take("agt_worker", timeout=3)
        self.assertEqual([d.envelope["id"] for d in again], [item["id"]])
        self.mail.ack(again)
        self.assertEqual(self.mail.take("agt_worker", timeout=0.5), [])


@unittest.skipUnless(HAVE_CLIENT and BINARY.is_file(), "nats-py or nats-server not available")
class LiveHost(unittest.TestCase):
    def test_host_starts_on_its_own_nats_and_stops_cleanly(self):
        import host as host_mod
        with tempfile.TemporaryDirectory() as tmp:
            h, http, parts = host_mod.start(Path(tmp) / "state", port=0, nats_port=bus.free_port())
            try:
                with urllib.request.urlopen(parts["url"] + "/api/health", timeout=5) as response:
                    self.assertTrue(json.loads(response.read())["ok"])
                self.assertNotEqual(parts["nats"].port, 4299, "never the default bus port")
                mode = (Path(tmp) / "state" / "owner-token").stat().st_mode & 0o777
                self.assertEqual(mode, 0o600)
            finally:
                host_mod.stop(h, http, parts)


if __name__ == "__main__":
    unittest.main()
