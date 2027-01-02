"""What changed since the owner last looked at Group, and what Main reads about a project. Offline."""
import unittest

from server import since
from studio import project_facts
from test_ledger import LedgerCase


class Since(LedgerCase):
    def look(self, minutes=0, here=True):
        self.now[0] += minutes * 60
        worlds = [{"id": "portfolio", "name": "Portfolio"}, {"id": "other", "name": "Other"}]
        return since.changes(self.host, worlds, here, now=self.now[0])

    def finish(self, text):
        self.now[0] += 60
        self.tool("agt_pmone", action="add", text=text)
        self.tool("agt_pmone", action="update", item="L1", status="done", evidence="Projects/Portfolio/hero.png")

    def test_the_first_look_has_nothing_before_it(self):
        self.finish("Three hero stills")
        self.assertEqual(self.look()["projects"], [])

    def test_a_look_shows_what_was_finished_since_the_one_before(self):
        self.look()
        self.finish("Three hero stills")
        (project,) = self.look(minutes=60)["projects"]
        self.assertEqual((project["name"], project["done"]), ("Portfolio", {"count": 1, "last": ["Three hero stills"]}))
        self.assertEqual(len(self.look(minutes=5)["projects"]), 1, "still the same look")
        self.assertEqual(self.look(minutes=60)["projects"], [], "the next one starts where that ended")

    def test_a_page_nobody_is_at_does_not_count_as_a_look(self):
        self.look()
        self.finish("Three hero stills")
        for _ in range(3):
            self.look(minutes=60, here=False)
        self.assertEqual(len(self.look()["projects"]), 1)


class Handoff(LedgerCase):
    def test_a_long_handoff_is_cut_and_a_link_is_never_followed(self):
        path = self.handoff("x" * (project_facts.HANDOFF_CAP + 100))
        text, _ = project_facts.read_handoff(self.studio, "portfolio")
        self.assertIn("cut at", text)
        path.unlink()
        path.symlink_to(self.vault / "Projects" / "Other")
        self.assertEqual(project_facts.read_handoff(self.studio, "portfolio"), (None, None))


if __name__ == "__main__":
    unittest.main()
