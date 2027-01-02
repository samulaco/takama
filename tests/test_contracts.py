"""The message contracts: outbox recovery, receipt facts, read consumption, lineage, durable budgets and a visible pause.

Fakes only; the tests run the pumps themselves.
"""
import tempfile
import time
import unittest
from pathlib import Path

from agents import delivery
from server import owner_api
from studio import studio as studio_mod
from core import threads
from core.coordination_store import CoordinationStore
from test_studio import Attached, ScriptedAgents, _until
from core.transport_fake import FakeTransport
from core.turns import Limits, TurnReceipts
from host_case import fake_mailroom

MAIN, PM, DES, RES = "agt_main", "agt_pm01", "agt_designer", "agt_researcher"


class Contracts(unittest.TestCase):
    def setUp(self, limits=None):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.store = CoordinationStore(root / "state")
        self.fake = ScriptedAgents()
        self.attached = Attached()
        self.transport = FakeTransport()
        self.mail = fake_mailroom(self.transport)
        self.receipts = TurnReceipts(self.store, limits=limits)
        deliverer = delivery.Deliverer({"claude": self.fake, "codex": self.fake}, self.attached, self.receipts)
        self.s = studio_mod.Studio(self.store, threads.ThreadBook(self.store), self.mail, deliverer,
                                   sleep=lambda _: time.sleep(0.01))
        self.fake.studio = self.s
        self.s.add_world("w", root / "Projects" / "W")
        desk = self.s.book.open("desk", root / "Operations", "Desk", [MAIN, studio_mod.ROBIN])
        self.s.set_desk(desk["id"])
        self.s.register(MAIN, name="Main", role="main", world="desk", provider="codex", session=MAIN)
        self.s.register(PM, name="PM", role="pm", world="w", provider="codex", session=PM, parent=MAIN)
        self.s.register(DES, name="designer", role="worker", world="w", provider="claude", session=DES, parent=PM)
        self.s.register(RES, name="researcher", role="worker", world="w", provider="codex", session=RES, parent=PM)
        self.pair = self.s._pair_thread(self.s.agent(DES), self.s.agent(RES))

    def tearDown(self):
        self.fake.finish()
        self.mail.close()
        self.store.close()
        self.tmp.cleanup()

    def pump_until(self, agent, check, timeout=5.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.s.pump(agent)
            if check():
                return True
            time.sleep(0.02)
        return check()

    # -- outbox ------------------------------------------------------------------------------------

    def test_a_failed_publish_stays_in_the_outbox_and_is_sent_once_later(self):
        real = self.mail.publish
        calls = {"n": 0}

        def flaky(item):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("broker down")
            return real(item)
        self.mail.publish = flaky
        entry = self.s.post(DES, self.pair, "can you check the teal?", to=[RES])
        self.assertEqual(len(self.receipts.unsent()), 1)
        self.assertEqual(self.s.flush_outbox(), 1)
        self.assertEqual(self.receipts.unsent(), [])
        self.assertTrue(self.pump_until(RES, lambda: any(t[0] == RES for t in self.fake.turns)))
        self.s.flush_outbox()
        time.sleep(0.1)
        self.s.pump(RES)
        self.assertEqual(len([t for t in self.fake.turns if t[0] == RES]), 1)
        self.assertTrue(self.s.receipt(entry["id"], RES)["enqueued"])

    def test_notice_ids_are_stable_so_a_resend_is_deduplicated(self):
        self.assertEqual(self.s._notice_id("evt_a", RES), self.s._notice_id("evt_a", RES))
        self.assertNotEqual(self.s._notice_id("evt_a", RES), self.s._notice_id("evt_a", DES))

    # -- receipt facts and reads -------------------------------------------------------------------

    def test_delivered_is_recorded_only_when_a_turn_carries_the_message(self):
        entry = self.s.post(DES, self.pair, "hello", to=[RES])
        self.assertIsNone(self.s.receipt(entry["id"], RES).get("delivered"))
        self.assertTrue(self.pump_until(RES, lambda: (self.s.receipt(entry["id"], RES) or {}).get("delivered")))

    def test_a_message_queued_to_an_attached_codex_is_queued_not_delivered(self):
        self.attached.who.add(RES)
        self.fake.enqueue = lambda session, notice: True
        entry = self.s.post(DES, self.pair, "while you're in the terminal", to=[RES])
        self.assertTrue(self.pump_until(RES, lambda: (self.s.receipt(entry["id"], RES) or {}).get("queued")))
        self.assertIsNone(self.s.receipt(entry["id"], RES).get("delivered"))

    def test_reading_consumes_so_the_doorbell_never_wakes_the_reader_again(self):
        entry = self.s.post(DES, self.pair, "read me before your doorbell rings", to=[RES])
        self.s.read(RES, self.pair)
        self.assertTrue(self.s.receipt(entry["id"], RES)["read"])
        for _ in range(10):
            self.s.pump(RES)
            time.sleep(0.02)
        self.assertEqual([t for t in self.fake.turns if t[0] == RES], [])

    # -- lineage, budgets and pause ----------------------------------------------------------------

    def test_a_reply_continues_its_chain_one_hop_deeper(self):
        question = self.s.post(DES, self.pair, "q", to=[RES], cause="evt_rootchain0001", hop=2)
        answer = self.s.post(RES, self.pair, "a", reply_to=question["id"])
        stored = self.store.tables["thread_entries"][answer["id"]]
        self.assertEqual(stored["cause"], "evt_rootchain0001")
        self.assertEqual(stored["hop"], 3)

    def test_a_post_inside_a_delivered_turn_inherits_that_turns_chain(self):
        def behave(s, me):
            s.post(me, self.pair, "answering inside my turn", to=[DES])
        self.fake.behaviors[RES] = behave
        first = self.s.post(DES, self.pair, "start", to=[RES], cause="evt_rootchain0002", hop=0)
        self.assertTrue(self.pump_until(RES, lambda: len(self.s.book.entries(self.pair)) >= 2))
        reply = self.s.book.entries(self.pair)[-1]
        self.assertEqual(reply["cause"], "evt_rootchain0002")
        self.assertEqual(reply["hop"], 1)
        self.assertNotEqual(reply["id"], first["id"])
        _until(lambda: not self.s.agent(RES)["busy"])

    def test_the_turn_rate_window_survives_a_restart(self):
        self.receipts.reserve(RES, [{"id": "evt_aaaa1111", "cause": "evt_aaaa1111", "hop": 0}])
        again = TurnReceipts(self.store)
        self.assertEqual(len(again._table("agent_turns")[RES]), 1)

    def test_a_team_over_budget_pauses_visibly_and_release_lets_it_continue(self):
        self.tearDown()
        self.setUp(limits=Limits(max_hop=12, chain_turns=1, agent_turns=20))
        self.s.post(DES, self.pair, "one", to=[RES], cause="evt_loopchain0001", hop=0)
        self.assertTrue(self.pump_until(RES, lambda: any(t[0] == RES for t in self.fake.turns)))
        _until(lambda: not self.s.agent(RES)["busy"])
        self.s.post(DES, self.pair, "two", to=[RES], cause="evt_loopchain0001", hop=1)
        self.assertTrue(self.pump_until(RES, lambda: self.s.agent(RES).get("paused")))
        state = owner_api.state(self.s)
        agent = next(a for a in state["agents"] if a["id"] == RES)
        self.assertEqual(agent["state"], "held")
        self.assertTrue(any(n["kind"] == "held" and "paused" in n["title"] for n in state["needs"]))
        self.s.release(RES)
        self.assertIsNone(self.s.agent(RES).get("paused"))
        self.assertTrue(self.pump_until(RES, lambda: len([t for t in self.fake.turns if t[0] == RES]) == 2))

    def test_repeated_holds_write_one_activity_line(self):
        self.attached.who.add(DES)
        self.s.post(RES, self.pair, "ping", to=[DES])
        for _ in range(6):
            self.s.pump(DES)
            time.sleep(0.01)
        lines = [a["text"] for a in self.store.tables.get("activity", {}).values() if "held (attached)" in a["text"]]
        self.assertEqual(len(lines), 1)


if __name__ == "__main__":
    unittest.main()
