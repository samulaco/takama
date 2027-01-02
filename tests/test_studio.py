"""End to end, offline: threads, a fake transport, delivery and the takama tools.

Fake providers take each turn as an agent would: through the tools, on their own thread, then signal the end.
"""
import tempfile
import threading
import time
import unittest
from pathlib import Path

from agents import delivery
from agents import providers
from studio import studio as studio_mod
from core import threads
from core.coordination_store import CoordinationStore
from core.transport_fake import FakeTransport
from core.turns import TurnReceipts
from host_case import fake_mailroom

MAIN, PM, DESIGNER, RESEARCHER, OTHER = ("agt_main", "agt_pm01", "agt_designer", "agt_researcher", "agt_other")


class ScriptedAgents(providers.Provider):
    """One fake provider for every agent: runs that agent's scripted behavior per turn."""
    name = "fake"

    def __init__(self):
        self.behaviors, self.turns, self.studio = {}, [], None
        self.runners = []

    def finish(self):
        """Wait for every scripted turn: one can still be recording its end after its reply shows."""
        for runner in self.runners:
            runner.join(timeout=3)
            if runner.is_alive():
                raise AssertionError("scripted turn did not finish before journal close")

    def status(self, session):
        return providers.Status(alive=True, busy=False)

    def deliver(self, session, notice, *, cwd, flags=()):
        self.turns.append((session, notice))
        behavior = self.behaviors.get(session)

        def run():
            if behavior:
                behavior(self.studio, session)
            self.studio.turn_ended(session)
        runner = threading.Thread(target=run, daemon=True)
        self.runners.append(runner)
        runner.start()
        return getattr(self, "renames", {}).get(session, session)


class Attached:
    def __init__(self):
        self.who = set()

    def attached(self, provider, session):
        return session in self.who


class Studio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.store = CoordinationStore(root / "state")
        self.fake = ScriptedAgents()
        self.attached = Attached()
        self.transport = FakeTransport()
        self.mail = fake_mailroom(self.transport)
        deliverer = delivery.Deliverer({"claude": self.fake, "codex": self.fake}, self.attached,
                                       TurnReceipts(self.store))
        self.s = studio_mod.Studio(self.store, threads.ThreadBook(self.store), self.mail, deliverer,
                                   sleep=lambda _: time.sleep(0.01))
        self.fake.studio = self.s
        self.s.add_world("color", root / "Projects" / "Color Demo")
        self.s.add_world("other", root / "Projects" / "Other")
        desk = self.s.book.open("desk", root / "Operations", "Desk", [MAIN, studio_mod.ROBIN])
        self.s.set_desk(desk["id"])
        self.s.register(MAIN, name="Main", role="main", world="desk", provider="codex", session=MAIN)
        self.s.register(PM, name="PM", role="pm", world="color", provider="codex", session=PM, parent=MAIN)
        self.s.register(DESIGNER, name="designer", role="worker", world="color", provider="claude",
                        session=DESIGNER, parent=PM)
        self.s.register(RESEARCHER, name="researcher", role="worker", world="color", provider="codex",
                        session=RESEARCHER, parent=PM)
        self.s.register(OTHER, name="other-worker", role="worker", world="other", provider="claude", session=OTHER)
        self.stop = threading.Event()
        self.pumper = threading.Thread(target=self._pump_forever, daemon=True)
        self.pumper.start()

    def _pump_forever(self):
        while not self.stop.is_set():
            for agent_id in list(self.s.agents()):
                try:
                    self.s.pump(agent_id)
                except Exception:
                    pass
            time.sleep(0.005)

    def tearDown(self):
        self.stop.set()
        self.pumper.join(timeout=2)
        self.fake.finish()
        self.mail.close()
        self.store.close()
        self.tmp.cleanup()

    def answer_questions(self, reply_text):
        def behave(s, me):
            for thread in s.store.tables.get("pair_threads", {}).values():
                try:
                    items = s.read(me, thread)
                except studio_mod.ToolError:
                    continue
                for item in items:
                    if item["from"] != me and not s.book.replies_to(item["id"]):
                        s.post(me, thread, reply_text, reply_to=item["id"])
        return behave

    def test_ask_gets_the_correlated_reply_with_no_relay(self):
        self.fake.behaviors[RESEARCHER] = self.answer_questions("Teal #1FA6A0: calm and accessible.")
        result = self.s.ask(DESIGNER, RESEARCHER, "Which teal, and why?", timeout=5)
        self.assertTrue(result["answered"])
        self.assertEqual(result["text"], "Teal #1FA6A0: calm and accessible.")
        text = Path(self.s.book.thread(result["thread"])["path"]).read_text()
        self.assertIn("Which teal, and why?", text)
        self.assertIn("calm and accessible", text)
        time.sleep(0.3)
        self.assertFalse(any(session == DESIGNER for session, _ in self.fake.turns),
                         "an answer returned by ask must not wake the asker again")

    def test_attached_agent_is_held_then_delivered_after_detach(self):
        self.attached.who.add(DESIGNER)
        self.fake.behaviors[DESIGNER] = self.answer_questions("got it")
        result = self.s.ask(RESEARCHER, DESIGNER, "Ping while Robin is attached?", timeout=0.3)
        self.assertFalse(result["answered"])
        self.assertFalse(any(session == DESIGNER for session, _ in self.fake.turns), "never woken under Robin")
        self.attached.who.clear()
        _until(lambda: self.s.book.replies_to(result["question"]))
        self.assertEqual(self.s.read(RESEARCHER, result["thread"])[-1]["text"], "got it")

    def test_cycle_guard_refuses_a_counter_ask(self):
        seen = {}

        def researcher(s, me):
            try:
                s.ask(me, DESIGNER, "What is it for?", timeout=0.2)
            except studio_mod.ToolError as exc:
                seen["error"] = str(exc)
            self.answer_questions("teal")(s, me)
        self.fake.behaviors[RESEARCHER] = researcher
        result = self.s.ask(DESIGNER, RESEARCHER, "Which teal?", timeout=5)
        self.assertTrue(result["answered"])
        self.assertIn("waiting on your answer", seen["error"])

    def test_report_goes_up_and_decision_reaches_robin(self):
        self.s.report(DESIGNER, "Palette done: teal + indigo.")
        _until(lambda: any(session == PM for session, _ in self.fake.turns))
        entry = self.s.request_decision(PM, "Ship the palette?", ["Ship", "One more round"])
        asked = self.s.read(PM, entry["thread"])
        self.assertNotEqual(entry["thread"], self.s.desk_thread())
        self.assertEqual(asked[-1]["id"], entry["id"])
        self.assertEqual(asked[-1]["text"], "Ship the palette?")
        self.assertEqual(asked[-1]["options"], ["Ship", "One more round"])
        self.assertEqual(entry["to"], [studio_mod.ROBIN])

    def test_hierarchy_governs_assign_not_talk(self):
        with self.assertRaises(studio_mod.ToolError):
            self.s.assign(DESIGNER, RESEARCHER, "do my work")
        self.s.assign(PM, RESEARCHER, "Find three accessible teals.")
        self.s.assign(MAIN, PM, "Run the palette study.")
        self.s.post(DESIGNER, self.s._pair_thread(self.s.agent(DESIGNER), self.s.agent(RESEARCHER)),
                    "peer chat is always allowed", to=[RESEARCHER])

    def test_work_sent_to_a_stopped_agent_is_refused_with_what_to_do(self):
        self.s.register("pm-other", name="other PM", role="pm", world="other", provider="claude",
                        session="pm-other", parent=MAIN)
        thread = self.s._pair_thread(self.s.agent("pm-other"), self.s.agent(PM))
        self.s.update(PM, stopped=True)
        with self.assertRaises(studio_mod.ToolError) as caught:
            self.s.post("pm-other", thread, "Draft the shortlist.", to=[PM])
        self.assertIn("propose_agent", str(caught.exception))
        self.assertIn("TAKAMA/handoff.md", str(caught.exception))
        with self.assertRaises(studio_mod.ToolError):
            self.s.ask("pm-other", PM, "are you there?", timeout=0.1)
        self.s.update(PM, stopped=False, failed="boom")
        with self.assertRaises(studio_mod.ToolError) as caught:
            self.s.post("pm-other", thread, "Draft the shortlist.", to=[PM])
        self.assertIn("has failed", str(caught.exception))

    def test_other_world_is_unreachable_except_through_main(self):
        with self.assertRaises(studio_mod.ToolError):
            self.s.ask(DESIGNER, OTHER, "hi?", timeout=0.1)
        self.assertNotIn(OTHER, [p["id"] for p in self.s.peers(DESIGNER)])
        self.assertIn(OTHER, [p["id"] for p in self.s.peers(MAIN)])

    def test_agent_session_follows_the_id_claude_continues_under(self):
        self.fake.adopts_session = True
        self.fake.renames = {DESIGNER: "designer-2"}
        self.s.post(PM, self.s._pair_thread(self.s.agent(PM), self.s.agent(DESIGNER)), "go", to=[DESIGNER])
        _until(lambda: self.s.agent(DESIGNER)["session"] == "designer-2")
        self.assertEqual(self.s.agent(RESEARCHER)["session"], RESEARCHER)

    def test_pms_reach_each_other_across_worlds_but_not_the_other_crew(self):
        self.s.register("pm-other", name="other PM", role="pm", world="other", provider="claude",
                        session="pm-other", parent=MAIN)
        self.assertIn("pm-other", [p["id"] for p in self.s.peers(PM)])
        self.assertIn(PM, [p["id"] for p in self.s.peers("pm-other")])
        self.assertNotIn(OTHER, [p["id"] for p in self.s.peers(PM)])
        self.assertNotIn(DESIGNER, [p["id"] for p in self.s.peers("pm-other")])
        self.assertNotIn("pm-other", [p["id"] for p in self.s.peers(DESIGNER)])

    def test_redelivered_event_does_not_cause_a_second_turn(self):
        self.s.report(RESEARCHER, "one report")
        _until(lambda: any(session == PM for session, _ in self.fake.turns))
        _until(lambda: not self.s.agent(PM)["busy"])
        before = len([t for t in self.fake.turns if t[0] == PM])
        item = self.transport.published[-1]
        self.mail.publish(dict(item))
        time.sleep(0.1)
        self.assertEqual(len([t for t in self.fake.turns if t[0] == PM]), before)


def _until(check, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.01)
    raise AssertionError("condition not reached in time")


if __name__ == "__main__":
    unittest.main()
