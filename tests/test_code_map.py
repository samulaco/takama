"""The code map and the screen index match the code: every file is placed, says what it does, and both are current."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import code_map  # noqa: E402
import screen_map  # noqa: E402


class Maps(unittest.TestCase):
    def test_every_file_is_placed_and_says_what_it_does(self):
        self.assertEqual(code_map.problems(), [])

    def test_every_screen_names_files_that_exist(self):
        self.assertEqual(screen_map.problems(), [])

    def test_the_code_map_is_current(self):
        self.assertEqual(code_map.MAP.read_text(encoding="utf-8"), code_map.build(), "run: python3 tools/code_map.py")

    def test_the_screen_index_is_current(self):
        self.assertEqual(screen_map.INDEX.read_text(encoding="utf-8"), screen_map.build(), "run: python3 tools/screen_map.py")


if __name__ == "__main__":
    unittest.main()
