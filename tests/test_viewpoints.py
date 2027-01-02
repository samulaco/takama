"""How an agent sees the work: its own lines, argued with by others, corrected by the owner."""
from unittest import TestCase

from tables import spatial
import test_spatial
from tables import viewpoints
from studio.studio import ToolError


class ViewpointTests(TestCase):
    def setUp(self):
        self.f = test_spatial.SpaceTests("setUp")
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.s = self.f.s

    def do(self, who, action, **args):
        return spatial.tool(self.s, self.f.viewer, who, "viewpoint", {"action": action, **args})

    def robin(self, who="a", **act):
        return viewpoints.owner(self.s, {"views": {"agent": who, **act}})["views"]

    def test_a_view_comes_back_when_its_agent_starts(self):
        self.do("a", "hold", text="Dark is distance, not absence", why="Every lamp I removed made it larger", **{"from": "One light is enough"})
        seen = spatial.tool(self.s, self.f.viewer, "a", "read_space", {})
        self.assertEqual([v["text"] for v in seen["your_views"]], ["Dark is distance, not absence"])
        self.assertNotIn("your_views", spatial.tool(self.s, self.f.viewer, "b", "read_space", {}))
        self.assertIn("Dark is distance", viewpoints.said(self.s.store.tables, "a"))
        self.assertEqual(viewpoints.said(self.s.store.tables, "b"), "")

    def test_views_stay_inside_their_project(self):
        key = self.do("a", "hold", text="Dark is distance", why="Seen it")["view"]
        self.assertEqual(self.do("b", "look")["others"], [])
        with self.assertRaisesRegex(ToolError, "another project"):
            self.do("b", "look", world="w")
        with self.assertRaisesRegex(ToolError, "another project"):
            self.do("b", "differ", view=key, why="No")

    def test_someone_differs_and_the_owner_changes_or_keeps(self):
        key = self.do("a", "hold", text="Dark is distance", why="Seen it")["view"]
        with self.assertRaisesRegex(ToolError, "your own"):
            self.do("a", "differ", view=key, why="x")
        self.do("m", "differ", view=key, why="In the harbour it is only dark")
        with self.assertRaisesRegex(ToolError, "already said"):
            self.do("m", "differ", view=key, why="Again")
        with self.assertRaisesRegex(ToolError, "Only its owner"):
            self.do("m", "change", view=key, text="Mine", why="x")
        point = self.do("a", "look")["yours"][0]["differ"][0]
        self.do("a", "keep", view=key, point=point["id"], why="The harbour is the exception")
        self.assertNotIn("differ", self.do("a", "look")["yours"][0])
        self.do("m", "differ", view=key, why="And the hold of the boat")
        point = self.do("a", "look")["yours"][0]["differ"][0]
        self.do("a", "change", view=key, point=point["id"], text="Dark is distance on open water", why="Two places broke it")
        v = self.robin()[0]
        self.assertEqual((v["text"], v["versions"][0]["text"], v["versions"][0]["because"], [d["answer"] for d in v["differ"]]),
                         ("Dark is distance on open water", "Dark is distance", self.s.agent("m")["name"], ["kept", "changed"]))

    def test_robins_correction_stays_until_robin_frees_it(self):
        key = self.do("a", "hold", text="Robin likes blue", why="Two blue takes were kept")["view"]
        v = self.robin(change={"id": key, "text": "Those two were kept for their silence"})[0]
        self.assertEqual((v["robin"], v["versions"][0]["because"]), (True, "you"))
        for action, more in (("change", {"text": "Robin likes blue"}), ("let_go", {})):
            with self.assertRaisesRegex(ToolError, "Robin's words"):
                self.do("a", action, view=key, why="x", **more)
        self.assertTrue(self.do("a", "look")["yours"][0]["robins_words"])
        self.robin(free={"id": key})
        self.do("a", "let_go", view=key, why="It was about one scene")
        self.assertEqual(self.do("a", "look")["yours"], [])
        self.assertEqual(self.robin(back={"id": key})[0]["state"], "held")
        with self.assertRaisesRegex(ToolError, "another agent"):
            self.robin("b", end={"id": key})
        self.assertEqual(self.robin(remove={"id": key}), [])

    def test_seven_lines_and_a_few_changes_an_hour(self):
        for i in range(viewpoints.HELD):
            self.do("a", "hold", text="Line %d" % i, why="x")
        with self.assertRaisesRegex(ToolError, "Seven"):
            self.robin(tell={"text": "One more"})
        self.do("a", "let_go", view=self.robin()[0]["id"], why="x")
        with self.assertRaisesRegex(ToolError, "this hour"):
            self.do("a", "hold", text="Again", why="x")
        self.robin(tell={"text": "Look longer before you cut"})
        for i in range(viewpoints.LET_GO + 5):
            key = self.robin()[0]["id"] if self.robin()[0]["state"] == "held" else next(v["id"] for v in self.robin() if v["state"] == "held")
            self.robin(end={"id": key})
            self.robin(tell={"text": "Told %d" % i})
        self.assertEqual(sum(v["state"] == "gone" for v in self.robin()), viewpoints.LET_GO)

    def test_bad_calls_are_refused(self):
        for bad in ({"action": "hold", "text": "x"}, {"action": "hold", "text": "x" * 201, "why": "y"}, {"action": "erase"}, {"action": "look", "why": "x"}):
            with self.assertRaises(ToolError):
                spatial.tool(self.s, self.f.viewer, "a", "viewpoint", bad)
        for bad in ({"views": {"tell": {"text": "x"}}}, {"views": {"agent": "a", "burn": {}}}, {"views": {"agent": "a", "tell": {"text": ""}}}):
            with self.assertRaises(ToolError):
                viewpoints.owner(self.s, bad)
