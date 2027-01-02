"""Local-only Main switch, receipt, privacy and billing tests."""
import time

from agents import hermes_main
from server import owner_api
from studio import studio
import test_hermes_worker as fixture


class HermesMain(fixture.Fixture):
    def setUp(self):
        super().setUp()
        self.hermes_seat()
        self.hermes.readiness = lambda: {"signed_in": True, "detail": "test"}
        self.hermes.version = lambda: "test"
        self.desk = self.studio.desk_thread()

    def switch(self, failed=False):
        if failed:
            self.studio.update("agt_main", failed="provider quota exhausted")
        else:
            self.studio.update("agt_main", stopped=True, rest="robin")
        self.host.robin_start_main({"provider": "hermes"})
        for _ in range(100):
            a = self.studio.agent("agt_main")
            if a.get("session") or a.get("failed"):
                break
            time.sleep(.015)
        self.assertFalse(a.get("failed"), self.store.tables.get("host_errors"))
        self.assertIsNotNone(a.get("session"))
        self.assertIsNone(a.get("grant"))
        self.assertEqual(a["provider"], "hermes")
        self.assertEqual(self.desk, self.studio.desk_thread())
        return a

    def send(self, text, **kw):
        return owner_api.act(self.studio, "post", {"thread": self.desk, "text": text, **kw},
                             open_terminal=None, adapters=self.host.adapters)

    def review(self, a, text):
        return hermes_main.PREFIX + a["session"] + "\n" + text

    def test_switch_then_explicitly_send_and_receive_on_original_desk(self):
        self.studio.robin_post(self.desk, "private earlier message")
        a = self.switch()
        self.studio.pump("agt_main")
        self.assertEqual(self.run.queries, [])
        with self.assertRaises(studio.ToolError):
            self.send("unreviewed text")
        with self.assertRaises(studio.ToolError):
            self.send(self.review(a, "draft"), attachments=[{"path": "never.md"}])
        self.send(self.review(a, "Draft a new brief"))
        def got_reply():
            return any(e["from"] == "agt_main" and e["thread"] == self.desk and "Serve, Held" in e["text"]
                       for e in self.store.tables["thread_entries"].values())
        self.assertTrue(self.pump_until("agt_main", got_reply, timeout=2), self.activity())
        self.assertEqual(self.run.queries, [hermes_main.INTRO + "Draft a new brief"])
        self.assertEqual(hermes_main.budget(self.studio, a)["hermes_budget"], {"left": 2, "today": 11})

    def test_stale_session_and_exhausted_budget(self):
        old = self.switch()
        new = self.switch()
        with self.assertRaises(studio.Conflict):
            self.send(self.review(old, "old"))
        for _ in range(3):
            self.hermes.calls.take(hermes_main.task(new["session"]))
        with self.assertRaises(studio.ToolError):
            self.send(self.review(new, "one too many"))
        self.assertEqual(self.run.queries, [])

    def test_blocked_adapter_never_replaces_main(self):
        self.hermes.blocked = self.hermes.BLOCKED
        self.studio.update("agt_main", stopped=True)
        with self.assertRaises(studio.ToolError):
            self.host.robin_start_main({"provider": "hermes"})
        self.assertEqual(self.studio.agent("agt_main")["provider"], "codex")
        self.assertEqual(self.run.queries, [])

    def test_failed_main_can_switch_but_daily_limit_survives_task_change(self):
        a = self.switch(failed=True)
        for i in range(self.hermes.calls.per_day):
            self.hermes.calls.take("task:other-" + str(i))
        self.assertEqual(hermes_main.budget(self.studio, a)["hermes_budget"]["today"], 0)
        b = self.switch()
        with self.assertRaises(studio.ToolError):
            self.send(self.review(b, "no budget"))
        self.assertEqual(self.run.queries, [])

    def test_queued_paid_message_never_crosses_to_a_new_session(self):
        a = self.switch()
        self.send(self.review(a, "previous task"))
        self.switch()
        self.studio.pump("agt_main")
        self.assertEqual(self.run.queries, [])
        self.assertTrue(any("stayed on the desk" in line for line in self.activity()), self.activity())
