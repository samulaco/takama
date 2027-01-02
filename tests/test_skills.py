"""The skills the / menu offers: only those the agent may open, as their own files describe them."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agents import read_scope
from work import skills

LISTS = (["Me", "Skills/private-one"], ["Skills"], [])


class Skills(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault = Path(self.tmp.name) / "vault"
        self.project = self.vault / "Projects" / "Film"
        self.project.mkdir(parents=True)
        self.add("weekly-review", "---\ntype: skill\n---\n# Weekly Review\n")
        self.add("anime-film", '---\nname: anime-film\ndescription: "Plan and review scenes."\n---\n')
        self.add("private-one", "---\ndescription: Not for agents\n---\n")
        (self.vault / "Skills" / "no-file").mkdir()
        self.lists = mock.patch.object(read_scope, "load", lambda *a: LISTS)
        self.lists.start()
        self.addCleanup(self.lists.stop)

    def add(self, name, text):
        folder = self.vault / "Skills" / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(text, encoding="utf-8")

    def names(self, **agent):
        found = skills.for_agent(self.vault, {"id": "agt_x", "role": "pm", "provider": "claude", **agent}, self.project)
        return [s["name"] for s in found]

    def test_a_lead_and_main_see_what_they_may_open(self):
        self.assertEqual(self.names(), ["Anime film", "Weekly review"])
        self.assertEqual(self.names(role="main", provider="codex"), ["Anime film", "Weekly review"])
        found = skills.for_agent(self.vault, {"id": "agt_x", "role": "pm", "provider": "claude"}, self.project)
        self.assertEqual(found[0], {"name": "Anime film", "path": "Skills/anime-film/SKILL.md", "about": "Plan and review scenes."})
        self.assertEqual(found[1]["about"], "", "a skill without a description still shows")

    def test_nothing_for_a_brand_without_files_or_a_vault_without_skills(self):
        self.assertEqual(self.names(provider="hermes", role="main"), [])
        self.assertEqual(skills.for_agent(None, {"id": "a", "role": "main", "provider": "claude"}, None), [])
        self.vault = Path(self.tmp.name) / "empty"
        self.vault.mkdir()
        self.assertEqual(self.names(), [])

    def test_when_the_folder_is_not_shared_only_main_sees_it(self):
        with mock.patch.object(read_scope, "load", lambda *a: (LISTS[0], [], [])):
            self.assertEqual((self.names(), len(self.names(role="main"))), ([], 2))

    def test_a_link_is_not_followed(self):
        outside = Path(self.tmp.name) / "outside.md"
        outside.write_text("---\ndescription: elsewhere\n---\n", encoding="utf-8")
        (self.vault / "Skills" / "linked").mkdir()
        os.symlink(outside, self.vault / "Skills" / "linked" / "SKILL.md")
        self.assertNotIn("Linked", self.names())


if __name__ == "__main__":
    unittest.main()
