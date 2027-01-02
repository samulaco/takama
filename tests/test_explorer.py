"""Background exploring: when a seat goes out, when it waits, and what it is sent with."""
from types import SimpleNamespace
from unittest import TestCase, mock

from tables import explorer
from tables import spatial
from studio import lookups
from studio import studio
import test_spatial as base

NOW = 1_800_000_000.0


class ExplorerTests(TestCase):
    def setUp(self):
        self.f = base.SpaceTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.s = self.f.s
        self.s.update("a", provider="claude")
        self.usage = mock.Mock()
        self.usage.hold.return_value = None
        host = SimpleNamespace(studio=self.s, viewer=self.f.viewer, usage=self.usage, _waking={}, adapters={}, state_root=self.f.root / "state")
        host.lookups = lookups.Lookups(host, clock=lambda: NOW)
        self.x = explorer.Explorer(host, clock=lambda: NOW)
        self.sent = []
        self.s._outbox_for = lambda *a: None
        self.s.flush_outbox = lambda entry: self.sent.append(entry)
        self.s._reach_seat = lambda *a, **k: None

    def on(self, **kw):
        return self.x.owner({"agent": "a", "on": True, "every": 60, "per_day": 2, **kw})

    def last(self):
        entry = self.s.store.tables["thread_entries"][self.sent[-1]]
        return self.s.book.texts(entry["thread"])[entry["id"]]

    def test_off_until_robin_says_so_then_paced_and_capped(self):
        self.assertIsNone(self.x.tick(NOW, force=True))
        self.on()
        self.assertEqual(self.x.tick(NOW, force=True), "a")
        self.assertIsNone(self.x.tick(NOW + 59 * 60, force=True))
        self.assertEqual(self.x.why_not("a", NOW + 59 * 60), "next in 2 min")
        self.assertEqual(self.x.tick(NOW + 61 * 60, force=True), "a")
        self.assertEqual(self.x.why_not("a", NOW + 125 * 60), "it explored enough today")
        self.assertIsNone(self.x.why_not("a", NOW + 25 * 3600))
        self.on(on=False)
        self.assertIsNone(self.x.tick(NOW + 25 * 3600, force=True))

    def test_it_waits_for_work_limits_and_robin(self):
        self.on()
        for change, why in (({"busy": True}, "working"), ({"paused": "x"}, "held"), ({"rest": "robin"}, "stopped")):
            self.s.update("a", **change)
            self.assertIn(why, self.x.why_not("a"))
            self.s.update("a", **{k: None for k in change})
        self.usage.hold.return_value = "the Claude plan's weekly limit is 90% used"
        self.assertIn("90%", self.x.why_not("a"))
        with self.assertRaises(studio.ToolError):
            self.x.owner({"agent": "a", "now": True})
        self.usage.hold.return_value = None
        for i in range(explorer.WAITING):
            self.f.call("propose_space", title=str(i), text="x", nodes=[])
        self.assertEqual(self.x.why_not("a"), "3 discoveries wait for you")

    def test_the_brief_carries_visible_work_and_robins_reasons(self):
        for path in ("Projects/w/WIP/a.png", "Projects/q/hidden.png", "Projects/w/TAKAMA/held/take.png"):
            file = self.f.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"x")
        key = self.f.call("propose_space", title="Cold open", text="x", nodes=[])["id"]
        spatial.owner_write(self.s, {"world": "w", "experiment": key, "status": "dismissed", "reason": "Too literal"})
        self.x.owner({"agent": "a", "now": True})
        text = self.last()
        self.assertIn("Projects/w/WIP/a.png", text)
        self.assertNotIn("hidden", text)
        self.assertNotIn("held", text)
        self.assertIn("dismissed: Cold open", text)
        self.assertIn("Too literal", text)
        first = self.x.view("w")["a"]["lens"]
        self.x.owner({"agent": "a", "now": True})
        self.assertNotEqual(first, self.x.view("w")["a"]["lens"])

    def test_looking_things_up_online_is_its_own_choice(self):
        self.on()
        self.x.owner({"agent": "a", "now": True})
        self.assertIn("with research", self.last())
        self.assertFalse(self.x.owner({"lookups": {"agent": "a", "on": False}})["on"])
        self.x.owner({"agent": "a", "now": True})
        self.assertNotIn("online", self.last())
        with self.assertRaises(studio.ToolError):
            self.x.owner({"lookups": {"agent": "a", "on": "yes"}})

    def test_bad_pace_is_refused(self):
        for bad in ({"every": 5}, {"per_day": 99}, {"every": True}, {"on": "yes"}):
            with self.assertRaises(studio.ToolError):
                self.on(**bad)
