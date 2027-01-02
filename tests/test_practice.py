"""Creative practice over multiple local sessions and changing permissions."""
import shutil
from unittest import TestCase, mock, skipUnless

from studio import studio
import test_explorer
from test_study_tools import png


class PracticeTests(TestCase):
    def setUp(self):
        fixture = test_explorer.ExplorerTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.host = fixture
        self.f = fixture.f
        self.f.s.update("b", provider="codex")
        self.path = "Areas/Design System/swatches.png"
        image = self.f.root / self.path
        image.parent.mkdir(parents=True)
        image.write_bytes(b"fixture")

    def act(self, action, caller="a", **args):
        return self.f.call("practice", caller=caller, action=action, **args)

    def owner(self, **args):
        return self.host.x.owner({"agent": "a", **args})

    def begin(self):
        return self.act("begin", title="Slow shadows", question="Can shade tell time?",
                        next="Draw a sundial", skill="composition")["id"]

    def test_continuity(self):
        key = self.begin()
        self.act("reflect", interest=key, note="Ink lost the edge", next="Try chalk")
        study = self.f.call("propose_space", title="Noon", text="Experiment", interest=key,
                            nodes=[], sources=[self.path])
        self.owner(now=True)
        for value in (key, "Try chalk", "Ink lost the edge", study["id"], self.path):
            self.assertIn(value, self.host.last())
        self.assertEqual(self.host.x.view("w")["a"]["lens"], "Slow shadows")
        self.f.store.close()
        self.f.open_store()
        self.assertEqual(self.act("browse")["interests"][0]["steps"][0]["note"], "Ink lost the edge")
        self.act("pause", interest=key)
        with self.assertRaises(studio.ToolError):
            self.act("reflect", interest=key, note="Still", next="Try")
        self.act("resume", interest=key)

    def test_only_your_own_practice(self):
        key = self.begin()
        self.act("pin", path=self.path, reason="Edges")
        other = self.act("browse", caller="b")
        self.assertFalse(other["interests"] or other["pins"])
        with self.assertRaises(studio.ToolError):
            self.act("pause", caller="b", interest=key)
        with self.assertRaises(studio.ToolError):
            self.f.call("propose_space", caller="b", title="Noon", text="Experiment", interest=key, nodes=[])
        with self.assertRaises(studio.ToolError):
            self.act("browse", agent="b")

    def test_owner_and_revocation(self):
        self.owner(pin=self.path, reason="Look again")
        self.assertFalse(self.host.sent)
        self.assertEqual(self.act("browse")["pins"][0]["by"], "Robin")
        for action in ("pin", "unpin"):
            with self.assertRaises(studio.ToolError):
                self.act(action, path=self.path)
        with mock.patch("agents.read_scope.load", return_value=([], [], [])):
            self.assertEqual(self.act("browse")["pins"], [])
            with self.assertRaises(studio.ToolError):
                self.f.call("propose_space", title="Hidden", text="x", sources=[self.path], nodes=[])
        self.owner(unpin=self.path)
        self.assertFalse(self.owner(inspiration=True)["pins"])

    def test_immutable_analysis_rechecks_enabled(self):
        def analyze(copy, skill):
            self.assertNotEqual(copy, self.f.root / self.path)
            self.assertEqual(copy.read_bytes(), b"fixture")
            self.owner(skills=[])
            return {}
        with mock.patch("work.study_tools.analyze", side_effect=analyze) as fn:
            for _ in range(2):
                with self.assertRaises(studio.ToolError):
                    self.act("analyze", path=self.path, skill="palette")
            fn.assert_called_once()
        with self.assertRaises(studio.ToolError):
            self.begin()
        with self.assertRaises(studio.ToolError):
            self.act("skills", skills=["palette"])
        self.assertEqual(self.act("browse")["skills"], [])
        self.assertTrue(self.act("begin", title="Snow", question="How quiet?", next="Listen"))

    @skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "local ffmpeg unavailable")
    def test_shared_design_reference_to_linked_study(self):
        png(self.f.root / self.path, 96, 96, lambda x, y: (250, 80, 0) if x < 48 else (0, 10, 75))
        path = self.act("browse")["items"][0]["path"]
        self.act("pin", path=path, reason="Complementary halves")
        interest = self.act("begin", title="Afterimages", question="What stays?", next="Look away", skill="palette")
        sample = self.act("analyze", path=path, skill="palette")
        colors = [s["hex"] for s in sample["swatches"]]
        self.assertGreaterEqual(len(colors), 2)
        study = self.f.call("propose_space", title="Echo", text="A trace of orange",
                            interest=interest["id"], sources=[path], nodes=[
                                {"kind": "palette", "items": colors, "x": 0, "y": 0, "w": 500, "h": 150}])
        self.assertEqual(self.owner(inspiration=True)["interests"][0]["study"], study["id"])
        self.assertFalse(self.host.sent)
