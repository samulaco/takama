"""The owner's edits save beside the original, never over it, and only inside an open project."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from work import annotations
from studio import studio
from core import threads
from work import versions
from work import viewer
from core.coordination_store import CoordinationStore


class VersionTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root / "Projects" / "Film"
        (self.folder / "TAKAMA").mkdir(parents=True)
        (self.root / "Knowledge").mkdir()
        self.note = self.folder / "Script.md"
        self.note.write_text("one")
        store = CoordinationStore(self.root / "state")
        self.addCleanup(store.close)
        self.s = studio.Studio(store, threads.ThreadBook(store), None, None, vault=self.root)
        self.s.add_world("film", self.folder)
        self.viewer = viewer.Viewer(self.root)

    def save(self, path="Projects/Film/Script.md", text="two", digest=None):
        digest = digest or annotations.content_hash(self.root / path)
        return versions.save(self.s, self.viewer, {"path": path, "text": text, "hash": digest})

    def test_each_save_is_a_new_version_and_the_original_stays(self):
        first = self.save()
        self.assertEqual(first["path"], "Projects/Film/Script-v2.md")
        self.assertEqual(self.save(first["path"], "three")["path"], "Projects/Film/Script-v3.md")
        self.assertEqual(self.save(text="four")["path"], "Projects/Film/Script-v4.md")
        self.assertEqual(self.note.read_text(), "one")
        self.assertEqual((self.folder / "Script-v2.md").read_text(), "two")
        self.assertEqual(len(self.viewer.versions(self.note)), 4)

    def test_a_file_that_changed_is_not_saved(self):
        digest = annotations.content_hash(self.note)
        self.note.write_text("an agent's newer text")
        with self.assertRaises(studio.Conflict):
            self.save(digest=digest)
        self.assertEqual([p.name for p in self.folder.glob("*.md")], ["Script.md"])

    def test_refuses_anything_outside_the_projects_writing(self):
        outside = self.root / "Knowledge" / "Fact.md"
        loose = self.root / "Projects" / "Loose.md"
        kept = self.folder / "TAKAMA" / "handoff.md"
        image = self.folder / "poster.png"
        code = self.folder / "tool.py"
        for path in (outside, loose, kept, image, code):
            path.write_text("x")
            with self.assertRaises(studio.ToolError, msg=path):
                self.save(path.relative_to(self.root).as_posix())
        (self.folder / "link.md").symlink_to(outside)
        for path in ("../x.md", "Projects/Film/link.md", "Projects/Film/gone.md"):
            with self.assertRaises(studio.ToolError, msg=path):
                self.save(path, digest="0" * 16)
        self.assertEqual(outside.read_text(), "x")

    def test_refuses_bad_requests(self):
        for body in ({}, {"path": "Projects/Film/Script.md", "text": "x"},
                     {"path": "Projects/Film/Script.md", "text": 4, "hash": "0"}):
            with self.assertRaises(studio.ToolError):
                versions.save(self.s, self.viewer, body)
        with self.assertRaises(studio.ToolError):
            self.save(text="a" * (versions.MAX_TEXT + 1))
