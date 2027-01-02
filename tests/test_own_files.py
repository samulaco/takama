"""File tools for an agent whose program has none: what they reach, and that every answer is a sentence."""
from pathlib import Path
import tempfile
import unittest

from agents import own_files

HOME = "Projects/Hotaru"


class OwnFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.vault = Path(tmp.name).resolve()
        for path, text in {HOME + "/a.md": "# Mine\nhello", HOME + "/WIP/b.txt": "Hello again", HOME + "/.hidden": "x",
                           HOME + "/TAKAMA/threads/t.md": "hello", HOME + "/TAKAMA/handoff.md": "where I was",
                           "Projects/Koma/k.md": "hello from Koma"}.items():
            (self.vault / path).parent.mkdir(parents=True, exist_ok=True)
            (self.vault / path).write_text(text)
        (self.vault / HOME / "link.md").symlink_to(self.vault / "Projects/Koma/k.md")
        (self.vault / HOME / "door").symlink_to(self.vault / "Projects/Koma")
        self.files = own_files.Files(self.vault / HOME, HOME)

    def call(self, name, **args):
        return self.files.call(name, args)

    def test_he_lists_and_searches_his_folder_without_links_or_closed_files(self):
        listed = self.call("list_files")
        self.assertEqual([line.split(" · ")[0] for line in listed.splitlines()],
                         [HOME + "/a.md", HOME + "/TAKAMA/handoff.md", HOME + "/WIP/b.txt"])
        self.assertEqual(self.call("list_files", folder="WIP"), HOME + "/WIP/b.txt · 11 bytes")
        self.assertEqual(self.call("search_files", words="hello"), HOME + "/a.md:2: hello\n" + HOME + "/WIP/b.txt:1: Hello again")

    def test_he_reads_by_either_way_of_writing_a_path(self):
        for path in ("a.md", HOME + "/a.md"):
            self.assertEqual(self.call("read_file", path=path), "1\t# Mine\n2\thello")
        self.assertEqual(self.call("read_file", path="a.md", from_line=2), "2\thello")

    def test_a_long_file_continues_from_a_line(self):
        (self.vault / HOME / "long.md").write_text("\n".join("line" for _ in range(own_files.LINES + 5)))
        self.assertIn("(more from line " + str(own_files.LINES + 1), self.call("read_file", path="long.md"))

    def test_he_writes_and_changes_his_own_files(self):
        self.assertEqual(self.call("write_file", path="pages/moon.html", text="<p>moon</p>"), "Wrote " + HOME + "/pages/moon.html, 11 characters")
        self.assertEqual(self.call("edit_file", path="pages/moon.html", old="moon", new="tide"), "Changed " + HOME + "/pages/moon.html")
        self.assertEqual((self.vault / HOME / "pages/moon.html").read_text(), "<p>tide</p>")
        self.assertIn("0 times", self.call("edit_file", path="pages/moon.html", old="moon", new="x"))

    def test_nothing_outside_his_folder_opens(self):
        for path in ("Projects/Koma/k.md", "../Koma/k.md", HOME + "/../Koma/k.md", str(self.vault / "Projects/Koma/k.md"), "/etc/hosts",
                     "link.md", "door/k.md", ".hidden", "TAKAMA/threads/t.md", "takama/Threads/t.md", "TAKAMA/held/x"):
            for name, more in (("read_file", {}), ("write_file", {"text": "x"}), ("edit_file", {"old": "hello", "new": "x"})):
                answer = self.call(name, path=path, **more)
                self.assertTrue(answer.startswith("Not done. "), (name, path, answer))
                self.assertNotIn("Koma\n", answer)
            self.assertIsNone(self.files.real(path), path)
        self.assertEqual((self.vault / "Projects/Koma/k.md").read_text(), "hello from Koma")
        self.assertFalse((self.vault / "Projects/Koma/new").exists())

    def test_a_wrong_call_is_answered_in_words(self):
        self.assertEqual(self.call("read_file"), "Not done. read_file takes: path, from_line")
        self.assertIn("exactly once", self.call("edit_file", path="a.md", old="", new="x"))
        self.assertIn("folder", self.call("write_file", path="WIP", text="x"))
        (self.vault / HOME / "p.png").write_bytes(b"\x89PNG\0")
        self.assertIn("preview_media", self.call("read_file", path="p.png"))

    def test_every_tool_has_a_step_the_page_can_say(self):
        self.assertEqual(set(own_files.STEPS), set(own_files.NAMES))


if __name__ == "__main__":
    unittest.main()
