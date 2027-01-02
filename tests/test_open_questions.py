"""What one agent asks another and nobody answers: one reminder, then Waiting for you. Offline, with a fake clock."""
import json

from studio import open_questions as oq
from agents import resident_home
from studio import studio as studio_mod
import test_workers
from tables import waiting


class AsksTests(test_workers.unittest.TestCase):
    def test_a_question_is_one_in_the_last_paragraph(self):
        for text in ("Which lamp?", "Done with the cut.\n\nWhich lamp? Then I go on.", 'Is it "the harbour?"', "**Which one?**"):
            self.assertTrue(oq.asks(text), text)
        for text in ("Why red? Because of the lamp.\n\nTake 3 is in.", "See https://a.b/c?d=e", "", None):
            self.assertFalse(oq.asks(text), text)


class QuestionTests(test_workers.SupervisionCase):
    def setUp(self):
        super().setUp()
        self.q = self.host.questions
        self.q.clock = lambda: self.now[0]
        self.q.started = self.q.looked = self.now[0]
        self.pair = self.studio._pair_thread(self.pm, self.w1)

    def later(self, seconds):
        """Time passes with Aki open: it looks every minute."""
        while seconds > 0:
            self.now[0] += min(60, seconds)
            seconds -= 60
            self.q.tick()

    def ask(self, text="Which lamp?", by="agt_pmone", to="agt_work1", **more):
        thread = self.studio._pair_thread(self.studio.agent(by), self.studio.agent(to))
        return self.call(by, "post", thread=thread, text=text, to=[to], **more)

    def host_lines(self, thread=None):
        return [e["text"] for e in self.studio.book.entries(thread or self.pair) if e["from"] == studio_mod.HOST_SENDER]

    def needs(self):
        return [n for n in self.host.robin_state()["needs"] if n["kind"] == "unanswered"]

    def test_one_reminder_then_robin(self):
        asked = self.ask()
        self.later(oq.WAIT - 60)
        self.assertEqual((self.host_lines(), self.needs()), ([], []))
        self.later(120)
        self.assertEqual(len(self.host_lines()), 1)
        self.assertIn("Which lamp?", self.host_lines()[0])
        self.assertIn(asked["id"], self.host_lines()[0])
        self.assertEqual(self.needs(), [], "the agent has time to answer first")
        self.later(oq.WAIT + 60)
        [need] = self.needs()
        self.assertEqual((need["agent"], need["asked_names"], need["world"], need["entry"]), ("agt_pmone", "Maker A", "portfolio", asked["id"]))
        self.later(5 * oq.WAIT)
        self.assertEqual(len(self.host_lines()), 1, "never a second reminder on its own")
        self.assertEqual(len(self.needs()), 1)
        state = self.host.robin_state()
        self.assertEqual(next(w["state"] for w in state["worlds"] if w["id"] == "portfolio"), "needs")

    def test_an_answer_counts_without_reply_to_and_wherever_it_is_written(self):
        self.ask()
        self.call("agt_work1", "post", thread=self.pair, text="The left one.")
        self.later(3 * oq.WAIT)
        self.assertEqual((self.host_lines(), self.q.open()), ([], []))
        self.assertFalse(self.q._table(), "a settled question is not kept")
        self.ask()
        room = self.studio.ensure_project_room("portfolio")
        for seat in ("agt_work1", "agt_pmone"):
            self.studio.book.join(room, seat)
        self.call("agt_work1", "post", thread=room, text="Left.", to=["agt_pmone"])
        self.assertEqual(self.q.open(), [])

    def test_an_answer_after_it_reached_robin_takes_it_away(self):
        self.ask()
        self.later(2 * oq.WAIT + 120)
        self.assertEqual(len(self.needs()), 1)
        self.call("agt_work1", "report", text="The left one.")
        self.assertEqual(self.needs(), [])

    def test_a_workers_status_line_answers_its_pm(self):
        self.ask("Can you make three more?")
        self.now[0] += 5
        self.call("agt_work1", "status", kind="working", text="Making them")
        self.assertEqual(self.q.open(), [])

    def test_only_what_waits_on_a_reply_is_kept(self):
        self.ask("Take 3 is approved.")
        self.assertEqual(self.q.open(), [])
        self.ask("Send me the palette.", needs_answer=True)
        self.assertEqual(len(self.q.open()), 1)
        self.ask("Found it, never mind.", needs_answer=False)
        self.assertEqual(self.q.open(), [])
        self.ask("Nice, isn't it?", needs_answer=False)
        self.assertEqual(self.q.open(), [])

    def test_asking_again_does_not_start_the_clock_over(self):
        self.ask("Which lamp?")
        self.later(oq.WAIT - 60)
        second = self.ask("Which lamp, left or right?")
        self.later(120)
        self.assertEqual([q["id"] for q in self.q.open()], [second["id"]])
        self.assertEqual(len(self.host_lines()), 1)

    def test_a_question_back_is_an_answer_and_a_new_question(self):
        self.ask()
        self.call("agt_work1", "post", thread=self.pair, text="For the poster or the title?")
        self.assertEqual([(q["from"], q["to"]) for q in self.q.open()], [("agt_work1", ["agt_pmone"])])

    def test_who_cannot_answer_is_not_reminded(self):
        self.ask()
        self.studio.update("agt_work1", stopped=True)
        self.later(oq.WAIT + 60)
        self.assertEqual(self.host_lines(), [])
        self.assertEqual(self.needs()[0]["why"], "Maker A is resting")

    def test_a_stuck_worker_is_raised_once_by_its_supervisor(self):
        self.ask()
        self.studio.store.commit({"worker_stuck": {"agt_work1": {"reason": "quiet", "cond": "busy", "ts": self.now[0]}}})
        self.later(4 * oq.WAIT)
        self.assertEqual((self.host_lines(), self.needs()), ([], []))

    def test_time_with_aki_closed_or_the_mac_asleep_does_not_count(self):
        self.ask()
        self.later(120)
        self.now[0] += 9 * 3600
        self.q.tick()
        self.assertEqual(self.host_lines(), [])
        self.later(oq.WAIT)
        self.assertEqual(len(self.host_lines()), 1)
        self.assertIn("9 hours", self.host_lines()[0])

    def test_it_ends_with_the_project_or_the_agent(self):
        self.ask()
        self.studio.update("agt_work1", retired=True)
        self.assertEqual(self.q.open(), [])

    def test_hotaru_is_left_alone(self):
        self.studio.register(resident_home.AGENT, name="Hotaru", role="pm", world="other", provider="claude", session="h", parent=None, cwd=None, preset=None)
        entry = {"id": "evt_x", "thread": self.pair, "seq": 9, "at": "2026", "from": "agt_pmone", "to": [resident_home.AGENT], "kind": "message"}
        self.q.heard(entry, "What do you see?", True)
        self.q.heard({**entry, "from": resident_home.AGENT, "to": ["agt_pmone"]}, "What do you see?", True)
        self.assertEqual(self.q.open(), [])

    def test_robin_answers_asks_again_or_lets_it_go(self):
        act = lambda **body: self.host.robin_studio("question", body)
        asked = self.ask()
        self.later(2 * oq.WAIT + 120)
        self.assertTrue(act(entry=asked["id"], do="again")["open"])
        self.assertEqual((len(self.host_lines()), self.needs()), (2, []))
        self.later(oq.WAIT + 60)
        self.assertEqual(len(self.needs()), 1, "still nothing: back to Robin")
        with self.assertRaises(studio_mod.ToolError):
            act(entry=asked["id"], do="answer", text="  ")
        self.assertFalse(act(entry=asked["id"], do="answer", text="The left one.")["open"])
        last = self.studio.book.entries(self.pair)[-1]
        self.assertEqual((last["from"], last["to"], last["reply_to"], last["text"]), ("robin", ["agt_pmone"], asked["id"], "The left one."))
        self.assertEqual(self.needs(), [])
        with self.assertRaises(studio_mod.Conflict):
            act(entry=asked["id"], do="drop")
        other = self.ask("And the frame?")
        act(entry=other["id"], do="drop")
        self.assertIn("Go on without", self.studio.book.entries(self.pair)[-1]["text"])
        self.assertEqual(self.q.open(), [])

    def test_main_sees_everything_open_in_one_call(self):
        self.ask()
        self.ask("Which take?", by="agt_pmtwo", to="agt_othr1")
        self.studio.update("agt_othr1", stopped=True)
        self.studio.request_decision("agt_pmone", "Warm or cool?", ["Warm", "Cool"])
        self.later(oq.WAIT + 60)
        said = self.call("agt_main", "project_status")
        self.assertEqual(sorted((w["who"], w["what"], w["about"]) for w in said["waiting_for_robin"]),
                         [("Other PM", "got no answer from Other Maker", "Which take?"), ("Portfolio PM", "asks Robin to decide", "Warm or cool?")])
        self.assertTrue(all(w["since"] for w in said["waiting_for_robin"]))
        self.assertEqual([(b["who"], b["asked"], b["reminded"]) for b in said["between_agents"]], [("Portfolio PM", "Maker A", True)])
        json.dumps(said)
        with self.assertRaises(studio_mod.ToolError):
            self.call("agt_pmone", "project_status")
        self.assertEqual([i["kind"] for i in waiting.view(self.studio, self.q)["items"]], ["asked"])

    def test_the_ask_tool_is_kept_and_a_message_goes_out_even_if_keeping_it_fails(self):
        out = self.studio.ask("agt_pmone", "agt_work1", "The left lamp", timeout=0)
        self.assertEqual([q["id"] for q in self.q.open()], [out["question"]])
        self.q._heard = None
        self.assertTrue(self.ask("Still there?")["id"])
