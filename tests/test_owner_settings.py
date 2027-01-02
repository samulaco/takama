"""Which settings file counts: the owner's own, or the shipped one before a studio is set up."""
import json
import tempfile
import unittest
from pathlib import Path

from core import owner_settings


class Find(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        (self.base / "home").mkdir()
        (self.base / "settings").mkdir()

    def env(self, settings):
        return {"TAKAMA_HOME": str(self.base / "home"), "TAKAMA_SETTINGS": str(settings)}

    def test_without_a_settings_folder_the_shipped_files_are_used(self):
        for name in owner_settings.NAMES:
            self.assertEqual(owner_settings.find(name, {}), owner_settings.ROOT / name)

    def test_a_settings_folder_without_its_private_list_stops_the_start(self):
        with self.assertRaisesRegex(RuntimeError, "private folders is missing"):
            owner_settings.find("privacy.json", self.env(self.base / "settings"))
        self.assertEqual(owner_settings.find("charter.json", self.env(self.base / "settings")), owner_settings.ROOT / "charter.json")

    def test_the_owners_file_wins(self):
        own = self.base / "settings" / "privacy.json"
        own.write_text(json.dumps({"private": ["Me", "Diary"], "shared": [], "rules": []}))
        self.assertEqual(owner_settings.find("privacy.json", self.env(self.base / "settings")), own)
        self.assertEqual(owner_settings.find("charter.json", self.env(self.base / "settings")), owner_settings.ROOT / "charter.json")

    def test_settings_inside_the_home_are_refused(self):
        inside = self.base / "home" / "TAKAMA"
        inside.mkdir()
        (inside / "privacy.json").write_text("{}")
        with self.assertRaises(RuntimeError):
            owner_settings.find("privacy.json", self.env(inside))
        link = self.base / "elsewhere"
        link.symlink_to(inside)
        with self.assertRaises(RuntimeError):
            owner_settings.find("privacy.json", self.env(link))

    def test_only_the_two_settings_files(self):
        with self.assertRaises(ValueError):
            owner_settings.find("../host.py", {})


if __name__ == "__main__":
    unittest.main()
