"""Media helper requests are owner-only drafts. No worker starts during these tests."""
from unittest.mock import Mock, patch

from studio import studio
from test_ledger import LedgerCase


def mock_sights():
    return patch("agents.resident_home.sights", lambda studio, agent: (str(studio.vault / "Projects/Portfolio"),) if agent["id"] == "agt_hotaru" else ())


class MediaHelper(LedgerCase):
    def setUp(self):
        super().setUp()
        self.studio.update("agt_pmone", grant=["Projects/Portfolio"])
        self.folder = self.vault / "Projects/Portfolio/Frames"
        self.folder.mkdir()
        self.host.launches.auto = Mock(side_effect=AssertionError("No auto-launch from a draft"))
        self.body = {"path": "Projects/Portfolio/Frames", "provider": "codex", "goal": "Find matching light",
                     "kind": "folder"}

    def test_hotaru_reads_every_project_but_leads_none_and_takes_no_task(self):
        for i in range(13):
            (self.folder / f"{i}.jpg").touch()
        self.studio.add_world("hotaru", self.vault / "Projects/Hotaru")
        self.studio.register("agt_hotaru", name="Hotaru", role="pm", world="hotaru", provider="codex", session="s-h")
        with mock_sights():
            card = self.host.robin_studio("media_helper", self.body)
        self.assertEqual(self.host.launches.get(card["request"])["request"]["parent"], "agt_pmone")
        with self.assertRaisesRegex(studio.ToolError, "takes none"):
            self.studio.assign("agt_main", "agt_hotaru", "Make a poster")

    def test_large_search_requires_review_even_for_auto_start_brands(self):
        for i in range(12):
            (self.folder / f"{i}.jpg").touch()
        with self.assertRaises(studio.ToolError):
            self.host.robin_studio("media_helper", self.body)
        (self.folder / "last.png").touch()
        card = self.host.robin_studio("media_helper", self.body)
        request = self.host.launches.get(card["request"])["request"]
        self.assertEqual(card["status"], "proposed")
        self.assertEqual(request["parent"], "agt_pmone")
        self.assertEqual(request["context"], "minimal")
        self.assertIn("five", request["task"])
        self.assertNotIn("koma", request)
        with self.assertRaises(studio.ToolError):
            self.host.robin_studio("media_helper", self.body)
        self.assertEqual(len(self.host.launches.view()), 1)

    def test_koma_remains_off_until_explicit_approval(self):
        (self.folder / "movie.mov").touch()
        args = dict(self.body, kind="movie", path=self.body["path"] + "/movie.mov")
        card = self.host.robin_studio("media_helper", args)
        request = self.host.launches.get(card["request"])["request"]
        self.assertTrue(request["koma_requested"])
        self.assertFalse(request.get("koma"))
        self.assertIn("movie.mov", request["task"])
        self.assertEqual(card["status"], "proposed")

    def test_cannot_queue_from_an_agent_or_outside_a_project(self):
        with self.assertRaises(studio.ToolError):
            self.host.call_tool("agt_main", "media_helper", self.body)
        for path in ("../outside", "Operations", "Projects/Portfolio/.hidden", "Projects/Portfolio/../Other"):
            with self.assertRaises(studio.ToolError):
                self.host.robin_studio("media_helper", dict(self.body, path=path))
        self.assertFalse(self.host.launches.view())
