"""Hotaru's record: every version is kept, apart from his folder, and pages get a picture."""
import os
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
import tempfile

from resident import resident_record as rr
from agents.resident_home import FOLDER

DAY = 1_800_000_000


class RecordTests(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.vault = Path(os.path.realpath(temp.name))
        self.home = self.vault / FOLDER
        self.home.mkdir(parents=True)
        self.shots = []
        self.new()

    def new(self):
        resident = SimpleNamespace(studio=SimpleNamespace(vault=self.vault))
        self.k = rr.Keeper(resident, shoot=self.shoot)
        self.k.pictures, self.take = lambda: None, self.k.pictures

    def shoot(self, page, name, target):
        self.shots.append((page.read_text(), name))
        target.write_bytes(b"png")

    def put(self, name, text, at):
        path = self.home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        os.utime(path, (DAY + at, DAY + at))

    def files(self):
        return sorted(p.name.partition(" ")[2] + "=" + p.read_text() for p in self.k.root().rglob("*") if p.is_file() and p.name != rr.INDEX)

    def test_a_change_keeps_the_version_before_it(self):
        self.put("moon.html", "one", 0)
        self.assertEqual(self.k.keep(), 1)
        self.assertEqual(self.k.keep(), 0)
        self.put("moon.html", "two", 60)
        self.k.keep()
        (self.home / "moon.html").unlink()
        self.k.keep()
        self.assertEqual(self.files(), ["moon.html=one", "moon.html=two"])

    def test_two_changes_in_one_second_are_both_kept_in_order(self):
        for i, text in enumerate(("one", "two", "three")):
            self.put("moon.html", text, i * .3)
            self.assertEqual(self.k.keep(), 1)
        self.assertEqual([f.read_text() for f in self.k.kept()["moon.html"]], ["one", "two", "three"])
        self.new()
        self.assertEqual(self.k.keep(), 0)

    def test_after_a_restart_nothing_is_kept_twice(self):
        self.put("moon.html", "one", 0)
        self.k.keep()
        self.new()
        self.assertEqual(self.k.keep(), 0)
        self.put("moon.html", "one", 90)
        self.assertEqual(self.k.keep(), 0)

    def test_handoffs_gifts_and_links_stay_out(self):
        for name in ("TAKAMA/handoff.md", "Gifts/sun.svg", ".hidden", "Hotaru.md"):
            self.put(name, "x", 0)
        outside = self.vault / "secret.txt"
        outside.write_text("secret")
        (self.home / "link.txt").symlink_to(outside)
        self.put("WIP/Screens/a.png", "shot", 0)
        self.k.keep()
        self.assertEqual(self.files(), ["WIP \u00b7 Screens \u00b7 a.png=shot"])

    def test_each_page_gets_one_picture_and_the_list_shows_it(self):
        self.put("moon.html", "one", 0)
        self.put("notes/taste.md", "words", 0)
        self.k.keep()
        self.assertEqual(self.take(), 1)
        self.assertEqual(self.take(), 0)
        self.assertEqual(self.shots, [("one", "moon.html")])
        self.put("moon.html", "two", 60)
        self.k.keep()
        self.take()
        view = self.k.view()
        self.assertTrue(view["pictures"][FOLDER + "/moon.html"].endswith("moon.html.png"))
        text = (self.vault / view["record"]).read_text()
        self.assertIn("version 2 of 2", text)
        self.assertEqual(text.count("![["), 2)
        self.assertEqual(list(self.k.kept()), ["moon.html", "notes \u00b7 taste.md"])

    def test_a_page_that_cannot_be_photographed_is_still_kept(self):
        def fail(*a):
            raise RuntimeError("no browser")
        self.k.shoot = fail
        self.put("moon.html", "one", 0)
        self.k.keep()
        self.assertEqual(self.take(), 0)
        self.assertEqual(self.files(), ["moon.html=one"])
