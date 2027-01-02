"""The page a project opens on: who may put what there, what the owner kept, and going back."""
from unittest import TestCase

from tables import overview
from tables import spatial
from studio import studio
import test_agreements as base


class OverviewTests(TestCase):
    agents = ("a", "c")

    def setUp(self):
        base.AgreementTests.setUp(self)
        self.s.register("c", name="C", role="worker", world="w", provider="fake")

    def do(self, who, *ops, note="A step"):
        return spatial.tool(self.s, self.f.viewer, who, "overview", {"action": "arrange", "note": note, "ops": list(ops)})["blocks"]

    def robin(self, **act):
        return overview.owner(self.s, {"overview": {"world": "w", **act}})

    def test_it_starts_with_live_blocks_and_everyone_adds_their_own(self):
        self.assertEqual([b["kind"] for b in self.robin()["blocks"]], list(overview.FIRST))
        a, b = self.agents
        first = self.do(a, {"op": "add", "kind": "words", "text": "A crossing at night", "size": "wide", "before": "needs"})[0]["id"]
        self.do(b, {"op": "add", "kind": "colors", "items": ["#0b1226", "#f6d79a"], "before": first})
        page = self.robin()
        self.assertEqual([x["kind"] for x in page["blocks"]][:3], ["colors", "words", "needs"])
        self.assertEqual((page["blocks"][1]["by"], page["back"]), (a, 2))
        for bad in ({"op": "change", "id": first, "text": "Mine now"}, {"op": "remove", "id": first}, {"op": "add", "kind": "crew"},
                    {"op": "add", "kind": "picture", "path": "/etc/x.png"}, {"op": "add", "kind": "words"}, {"op": "add", "kind": "panel"},
                    {"op": "add", "kind": "drawing", "show": {"kind": "note", "text": "x"}}, {"op": "move", "id": "gone"}):
            with self.assertRaises(studio.ToolError, msg=str(bad)):
                self.do(b, bad)

    def test_what_robin_keeps_stays_in_its_place(self):
        a, b = self.agents
        first = self.do(a, {"op": "add", "kind": "words", "text": "A crossing at night", "before": "open"})[0]["id"]
        self.robin(keep={"id": first, "on": True})
        with self.assertRaisesRegex(studio.ToolError, "Robin kept"):
            self.do(a, {"op": "change", "id": first, "text": "Other"})
        now = self.do(b, {"op": "add", "kind": "words", "text": "Over it", "before": first})
        self.assertEqual(now[0]["id"], first)
        self.robin(keep={"id": first, "on": False})
        self.assertNotEqual(self.do(b, {"op": "move", "id": first})[0]["id"], first)

    def test_robin_goes_back_a_step_unless_the_page_moved_on(self):
        a, b = self.agents
        self.do(a, {"op": "remove", "id": "crew"})
        page = self.robin()
        self.do(b, {"op": "remove", "id": "agreed"})
        with self.assertRaisesRegex(studio.ToolError, "Look again"):
            self.robin(undo=page["step"])
        back = self.robin(undo=self.robin()["step"])
        self.assertIn("agreed", [x["id"] for x in back["blocks"]])
        self.assertNotIn("crew", [x["id"] for x in back["blocks"]])
        self.assertEqual(self.robin(write={"text": "Mine"})["blocks"][0]["by"], "robin")

    def test_steps_are_limited(self):
        a = self.agents[0]
        for i in range(overview.STEPS):
            self.do(a, {"op": "move", "id": "crew", "size": ("small", "wide")[i % 2]})
        with self.assertRaisesRegex(studio.ToolError, "Enough changes"):
            self.do(a, {"op": "move", "id": "crew", "size": "half"})

    def test_the_mood_is_chosen_kept_and_taken_back(self):
        def mood(**op):
            return spatial.tool(self.s, self.f.viewer, "a", "overview", {"action": "arrange", "note": "From the dusk take", "ops": [{"op": "mood", **op}]})
        mood(sky=["#d98a4e", "#1c3f7a"], light="right")
        mood(voice="serif")
        now = self.robin()
        self.assertEqual({k: now["mood"][k] for k in ("sky", "light", "voice")}, {"sky": ["#d98a4e", "#1c3f7a"], "light": "right", "voice": "serif"})
        for bad in ({}, {"sky": ["red"]}, {"sky": ["#d98a4e"] * 4}, {"light": "url(x)"}, {"voice": "Papyrus"}, {"sky": ["#d98a4e"], "id": "open"}):
            with self.assertRaises(studio.ToolError):
                mood(**bad)
        self.assertTrue(self.robin(mood={"keep": True})["mood"]["kept"])
        with self.assertRaisesRegex(studio.ToolError, "kept the mood"):
            mood(light="left")
        self.assertNotIn("mood", self.robin(mood={"clear": True}))
        self.assertEqual(self.robin(undo=self.robin()["step"])["mood"]["voice"], "serif")
