"""What agents left open between them reaches the owner's inbox, and leaves it once settled."""
from unittest import TestCase

from tables import agreements
from tables import spatial
import test_spatial
from tables import waiting


class WaitingTests(TestCase):
    def setUp(self):
        self.f = test_spatial.SpaceTests("setUp")
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.s = self.f.s

    def kinds(self):
        return sorted((i["kind"], i["text"]) for i in waiting.view(self.s)["items"])

    def test_suggestions_doubts_and_differences_until_settled(self):
        self.assertEqual(waiting.view(self.s), {"items": [], "more": 0})
        tool = lambda name, **args: spatial.tool(self.s, self.f.viewer, "a", name, args)
        line = agreements.owner(self.s, {"agreed": {"world": "w", "add": {"text": "One lamp"}}})["items"][0]
        tool("agreements", action="suggest", text="Short titles", why="They pull the eye")
        tool("agreements", action="doubt", agreement=line["id"], why="The harbour has its own")
        spatial.owner_write(self.s, {"world": "w", "revision": 0, "nodes": [{"id": "n", "kind": "note", "x": 0, "y": 0, "w": 200, "h": 100, "text": "Open on the lamp"}]})
        tool("edit_space", note="Another view", ops=[{"op": "add", "kind": "callout", "on": "n", "u": .5, "v": .5, "x": 300, "y": 0, "stance": "differs", "text": "Open on the dark"}])
        self.assertEqual(self.kinds(), [("differs", "Open on the dark"), ("doubts", "The harbour has its own"), ("suggests", "Short titles")])
        seen = next(i for i in waiting.view(self.s)["items"] if i["kind"] == "differs")
        self.assertEqual((seen["about"], seen["board"], seen["world"]), ("Open on the lamp", "w", "w"))
        now = spatial.owner_read(self.s, "w")
        spatial.owner_write(self.s, {"world": "w", "revision": now["revision"],
                                     "nodes": [{**n, "settled": "kept"} if n.get("stance") else n for n in now["nodes"]]})
        self.assertEqual([k for k, _ in self.kinds()], ["doubts", "suggests"])
