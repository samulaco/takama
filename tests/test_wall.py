"""The project wall: which files become tiles, and what each says about itself."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from server import owner_api
from studio import studio as studio_mod
from work import viewer as viewer_mod


class WallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault = Path(os.path.realpath(self.tmp.name))
        self.folder = self.vault / "Projects" / "Paper Kite"
        self.viewer = viewer_mod.Viewer(self.vault)
        self.clock = 1_700_000_000

    def put(self, rel, text="x"):
        path = self.folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        self.clock += 60
        os.utime(path, (self.clock, self.clock))
        return "Projects/Paper Kite/" + rel

    def names(self, **kw):
        return [i["path"][len("Projects/Paper Kite/"):] for i in self.viewer.reviewable("Projects/Paper Kite", **kw)["items"]]

    def test_reviewable_things_newest_first_and_nothing_else(self):
        self.put("Paper Kite.md"); self.put("README.md"); self.put("Look.md")
        for rel in ("WIP/board.html", "Takes/kite/round-1/a/take-01.png", "WIP/notes.md", "Final/cut.mp4", "Input/References/sky.jpg"):
            self.put(rel)
        for rel in ("Input/References/References.md", "TAKAMA/handoff.md", "TAKAMA/held/secret.png", "CODE/ui/logo.png", "WIP/data.json", "WIP/tool.py", ".cache/x.png",
                    "Takes/kite/round-1/a/take-01.md", "Takes/kite/round-1/a/take-01-original.png"):
            self.put(rel)
        self.assertEqual(self.names(), ["Input/References/sky.jpg", "Final/cut.mp4", "WIP/notes.md",
                                        "Takes/kite/round-1/a/take-01.png", "WIP/board.html"])

    def test_a_project_inside_this_one_keeps_its_own_wall(self):
        self.put("Sub/Sub.md"); self.put("Sub/inside.png"); self.put("WIP/mine.png")
        self.assertEqual(self.names(), ["WIP/mine.png"])

    def test_versions_are_one_tile_showing_the_newest(self):
        self.put("WIP/poster-v1.png"); self.put("WIP/poster-v3.png"); self.put("Final/poster-v2.png")
        items = self.viewer.reviewable("Projects/Paper Kite")["items"]
        self.assertEqual([(i["name"], i["versions"]) for i in items], [("poster-v2.png", 1), ("poster-v3.png", 2)])

    def test_numbered_files_are_separate_things_not_versions(self):
        for name in ("shot_01.png", "shot_02.png", "image (1).png", "image (2).png", "Frame v4.png", "Frame v5.png"):
            self.put("WIP/" + name)
        self.assertEqual([i["name"] for i in self.viewer.reviewable("Projects/Paper Kite")["items"]],
                         ["Frame v5.png", "image (2).png", "image (1).png", "shot_02.png", "shot_01.png"])

    def test_the_limit_says_how_many_there_are(self):
        for n in range(5):
            self.put("WIP/shot %s.png" % chr(97 + n))
        found = self.viewer.reviewable("Projects/Paper Kite", limit=2)
        self.assertEqual((len(found["items"]), found["total"], found["partial"]), (2, 5, False))

    def test_links_out_of_the_project_are_not_followed(self):
        self.put("WIP/mine.png")
        outside = self.vault / "Elsewhere"
        outside.mkdir()
        (outside / "private.png").write_text("x")
        (self.folder / "WIP" / "link").symlink_to(outside)
        (self.folder / "WIP" / "link.png").symlink_to(outside / "private.png")
        self.assertEqual(self.names(), ["WIP/mine.png"])

    def test_a_missing_folder_is_an_empty_wall(self):
        self.assertEqual(self.viewer.reviewable("Projects/Nowhere")["items"], [])

    def studio(self, entries=(), takes=None):
        tables = {"worlds": {"kite": {"id": "kite", "name": "Paper Kite", "folder": str(self.folder)}},
                  "thread_entries": {str(i): e for i, e in enumerate(entries)}}
        book = SimpleNamespace(of_kind=lambda kind: [e for e in entries if e["kind"] == kind])
        return SimpleNamespace(store=SimpleNamespace(tables=tables), book=book, agents=lambda: {"agt": {"name": "Maker 1"}},
                               takes=SimpleNamespace(for_path=(takes or {}).get))

    def test_each_tile_says_where_it_came_from(self):
        take, ref = self.put("Takes/r/take-01.png"), self.put("Input/References/sky.jpg")
        draft, made, mine = self.put("Exploration/Maker/draft.png"), self.put("WIP/page.html"), self.put("WIP/mine.png")
        wall = owner_api.project_wall(self.studio(
            entries=[{"kind": "report", "at": "2026-12-12", "from": "agt", "receipts": [{"path": made}]}],
            takes={take: {"maker": "agt", "label": "3", "status": "picked"}}), self.viewer, "kite")
        tiles = {i["path"]: (i["source"], i["by"], i["take"]) for i in wall["items"]}
        self.assertEqual(tiles, {take: ("generated", "Maker 1", {"label": "3", "status": "picked"}), ref: ("reference", None, None),
                                 draft: ("generated", None, None), made: ("generated", "Maker 1", None), mine: ("file", None, None)})

    def test_an_unknown_project_is_refused(self):
        with self.assertRaises(studio_mod.ToolError):
            owner_api.project_wall(self.studio(), self.viewer, "nope")


if __name__ == "__main__":
    unittest.main()
