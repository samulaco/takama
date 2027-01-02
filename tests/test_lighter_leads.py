"""What Main and PMs are given: shorter rules, and the lines of Main's conversation about their project."""
import tempfile
import unittest
from pathlib import Path

from agents import grants
from studio import launch
from agents import read_scope
from core import vault_home
from host_case import only_own_tests
import test_studio
from test_studio import MAIN, PM, RESEARCHER

ROOT = vault_home.find()
SECTIONS = ("## Concurrent Work", "## Folder Map", "### Lead-briefed subtasks (Stage 2)",
            "## Presenting information to Robin")


class LeadRules(unittest.TestCase):
    def sight(self, role, base):
        return read_scope.for_agent(base / "vault", role, base / "vault" / "Projects" / "A")

    def test_leads_get_security_whole_and_only_the_lead_sections_of_agents(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "vault" / "Projects" / "A").mkdir(parents=True)
            full = (ROOT / "AGENTS.md").read_bytes()
            for name in ("AGENTS.md", "SECURITY.md"):
                (base / "vault" / name).write_bytes((ROOT / name).read_bytes())
            sizes = {}
            for role in ("main", "pm", "worker"):
                sight = self.sight(role, base)
                rules = Path(sight.copy_rules(base / role, worker=role == "worker", lead=role in ("main", "pm")))
                self.assertEqual((rules / "SECURITY.md").read_bytes(), (ROOT / "SECURITY.md").read_bytes())
                sizes[role] = (rules / "AGENTS.md").stat().st_size
                text = (rules / "AGENTS.md").read_text()
                if role != "worker":
                    for heading in SECTIONS:
                        self.assertIn(heading, text)
                    self.assertIn("**Lead brief checklist**", text)
                    for left_out in ("## Memory Rules", "## Weekly Review Prompt", "### Code organization standard"):
                        self.assertNotIn(left_out, text)
            self.assertLess(sizes["main"], len(full) // 2)
            self.assertGreater(sizes["main"], sizes["worker"])

    def test_an_unfamiliar_layout_keeps_the_whole_file(self):
        self.assertEqual(read_scope._lead_rules(b"# Other\n\n## Folder Map\nx\n"), b"# Other\n\n## Folder Map\nx\n")


class PolicyRaise(unittest.TestCase):
    def test_launch_follows_the_policy(self):
        self.assertEqual(launch.POLICY, grants.POLICY)


@only_own_tests
class MainLinesReachThePm(test_studio.Studio):
    def desk_says(self, *lines):
        desk = self.s.desk_thread()
        for line in lines:
            self.s.robin_post(desk, line)

    def test_the_pm_gets_main_lines_that_mention_its_project(self):
        self.s.add_world("paper", Path(self.tmp.name) / "Projects" / "Paper Boats", name="Paper Boats")
        self.s.register("agt_pm_p", name="PM2", role="pm", world="paper", provider="codex", session="agt_pm_p", parent=MAIN)
        self.desk_says("Remember the Paper Boats palette is warm.\nUnrelated line.", "color demo needs more blue")
        text = self.s.main_lines_for("paper")
        self.assertIn("Robin: Remember the Paper Boats palette is warm.", text)
        self.assertNotIn("Unrelated", text)
        self.assertNotIn("more blue", text)

    def test_the_block_is_capped_to_ten_lines_and_two_thousand_characters(self):
        self.desk_says(*["color demo note %d " % i + "x" * 250 for i in range(30)])
        block = self.s.main_lines_for("color")
        self.assertLessEqual(len(block.split(":\n", 1)[1].splitlines()), 10)
        self.assertLessEqual(len(block.split(":\n", 1)[1]), 2000)
        self.assertIn("note 29", block)
        self.assertNotIn("note 5 ", block)

    def test_no_match_leaves_the_brief_alone_and_a_pm_assigning_a_worker_adds_nothing(self):
        self.desk_says("nothing relevant here")
        self.assertEqual(self.s.main_lines_for("color"), "")
        entry = self.s.assign(PM, RESEARCHER, "Go.")
        self.assertEqual(self.s.book.texts(entry["thread"])[entry["id"]], "Go.")


if __name__ == "__main__":
    unittest.main()
