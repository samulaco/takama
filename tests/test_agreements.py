"""What a project agreed: agents read it, suggest and question; only the owner makes it stand."""
from unittest import TestCase

from tables import agreements
from tables import spatial
import test_spatial
from studio.studio import ToolError


class AgreementTests(TestCase):
    def setUp(self):
        self.f = test_spatial.SpaceTests("setUp")
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.s = self.f.s

    def robin(self, world="w", **act):
        return agreements.owner(self.s, {"agreed": {"world": world, **act}})["items"]

    def do(self, who, action, **args):
        return spatial.tool(self.s, self.f.viewer, who, "agreements", {"action": action, **args})

    def test_agents_see_what_stands_with_their_canvas(self):
        self.robin(add={"text": "One light in every shot", "why": "The dark carries the distance"})
        seen = spatial.tool(self.s, self.f.viewer, "a", "read_space", {})
        self.assertEqual([a["text"] for a in seen["agreed"]], ["One light in every shot"])
        self.assertEqual(self.do("b", "look")["agreed"], [])
        with self.assertRaisesRegex(ToolError, "another project"):
            self.do("b", "look", world="w")

    def test_a_suggestion_stands_only_when_robin_says_so(self):
        key = self.do("a", "suggest", text="No music before the harbour", why="Silence makes the arrival")["agreement"]
        self.assertEqual(self.do("a", "look")["agreed"], [])
        self.assertEqual(self.do("a", "look")["suggested"][0]["id"], key)
        with self.assertRaisesRegex(ToolError, "already here"):
            self.do("a", "suggest", text="no music  before the HARBOUR", why="x")
        self.robin(accept={"id": key})
        self.assertEqual(self.do("a", "look")["agreed"][0]["text"], "No music before the harbour")

    def test_a_doubt_changes_the_line_and_the_old_wording_stays(self):
        a = self.robin(add={"text": "One light in every shot"})[0]
        with self.assertRaises(ToolError):
            self.do("a", "doubt", agreement=a["id"], why=" ")
        with self.assertRaises(ToolError):
            self.do("b", "doubt", agreement=a["id"], why="Not mine to question")
        self.do("a", "doubt", agreement=a["id"], why="The harbour needs two", instead="One light until the harbour")
        with self.assertRaisesRegex(ToolError, "already questioned"):
            self.do("a", "doubt", agreement=a["id"], why="Again")
        self.assertEqual(self.do("a", "look")["agreed"], [{"id": a["id"], "text": "One light in every shot", "questioned": True}])
        doubt = self.robin()[0]["doubts"][0]
        now = self.robin(change={"id": a["id"], "text": doubt["instead"], "why": doubt["why"], "doubt": doubt["id"]})[0]
        self.assertEqual((now["text"], now["versions"][0]["text"], now["versions"][0]["because"], now["doubts"][0]["answer"]),
                         ("One light until the harbour", "One light in every shot", "A", "changed"))
        with self.assertRaisesRegex(ToolError, "answered"):
            self.robin(keep={"id": a["id"], "doubt": doubt["id"]})

    def test_keeping_letting_go_and_taking_back(self):
        a = self.robin(add={"text": "Handheld only"})[0]
        self.do("a", "doubt", agreement=a["id"], why="The titles shake")
        now = self.robin(keep={"id": a["id"], "doubt": self.robin()[0]["doubts"][0]["id"], "why": "That is the point"})[0]
        self.assertEqual((now["text"], now["doubts"][0]["answer"], now["doubts"][0]["reply"]), ("Handheld only", "kept", "That is the point"))
        self.robin(end={"id": a["id"]})
        self.assertEqual(self.do("a", "look")["agreed"], [])
        self.robin(back={"id": a["id"]})
        self.assertEqual(len(self.do("a", "look")["agreed"]), 1)
        self.assertEqual(self.robin(remove={"id": a["id"]}), [])

    def test_bad_input(self):
        for act in ({"add": {"text": ""}}, {"add": {"text": "x" * 300}}, {"add": {"text": "x", "by": "a"}}, {"keep": {"id": "nope"}},
                    {"accept": {"id": None}}, {"fly": {}}, {"add": []}):
            with self.assertRaises(ToolError, msg=str(act)):
                self.robin(**act)
        with self.assertRaises(ToolError):
            self.robin(world="nowhere")
