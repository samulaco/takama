"""A Hermes launch card carries its cost note, and the deliverer is given the thread book."""
import inspect
import unittest

from studio import launches
from agents import providers
import host as host_mod
from host_case import HostCase


class LaunchNotes(HostCase):
    def test_the_deliverer_has_the_thread_book(self):
        self.assertIn("deliverer.book = studio.book", inspect.getsource(host_mod))

    def test_a_hermes_launch_carries_its_cost_note_and_others_do_not(self):
        view = self.host.launches.view()
        for entry in view:
            self.assertIn("card_note", entry)
            expected = providers.HermesCLI.CARD_NOTE if entry.get("provider") == "hermes" else None
            self.assertEqual(entry["card_note"], expected)
        self.assertTrue(providers.HermesCLI.CARD_NOTE)

    def test_the_launch_view_source_names_the_note(self):
        self.assertTrue(hasattr(launches, "providers"))


if __name__ == "__main__":
    unittest.main()
