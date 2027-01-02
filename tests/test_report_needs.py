"""A report can say what it needs: a "Needs you" item until the owner answers or dismisses it. No host, no real agents."""
import tempfile
import unittest
from pathlib import Path

from agents import delivery
from server import owner_api
from studio import launch
from studio import studio as studio_mod
from core import threads
from core.coordination_store import CoordinationStore
from host_case import fake_mailroom
from test_owner_api import FakeAdapter, FakeAttach
from core.turns import TurnReceipts

MAIN, PM, WORKER = "agt_main", "agt_pm01", "agt_worker"
ROBIN = studio_mod.ROBIN


def build(vault):
    store = CoordinationStore(vault / "state")
    mail = fake_mailroom()
    deliverer = delivery.Deliverer({"fake": FakeAdapter()}, FakeAttach(), TurnReceipts(store))
    return studio_mod.Studio(store, threads.ThreadBook(store), mail, deliverer, vault=vault)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault = Path(self.tmp.name)
        self.studio = build(self.vault)
        s = self.studio
        s.add_world("w", self.vault / "Projects" / "W")
        desk = s.book.open("desk", self.vault / "Operations", "Desk", [MAIN, ROBIN])
        s.set_desk(desk["id"])
        s.register(MAIN, name="Main", role="main", world="desk", provider="fake", session="s-main")
        s.register(PM, name="PM", role="pm", world="w", provider="fake", session="s-pm", parent=MAIN)
        s.register(WORKER, name="designer", role="worker", world="w", provider="fake", session="s-w", parent=PM)

    def state(self):
        return owner_api.state(self.studio)

    def kinds(self):
        return [n["kind"] for n in self.state()["needs"]]


class NeedsShow(Fixture):
    def test_a_need_is_stored_and_listed_as_a_needs_item(self):
        entry = self.studio.report(PM, "Done\nthe cut", needs="  Pick  the\n ending ")
        self.assertEqual(self.studio.store.tables["thread_entries"][entry["id"]]["needs"], "Pick the ending")
        item = [n for n in self.state()["needs"] if n["kind"] == "report_need"][0]
        self.assertEqual((item["entry"], item["title"], item["agent"], item["world"]),
                         (entry["id"], "Pick the ending", PM, "w"))
        world = [w for w in self.state()["worlds"] if w["id"] == "w"][0]
        self.assertEqual(world["state"], "needs")
        self.assertEqual(self.state()["reports"][0]["needs"], "Pick the ending")

    def test_empty_long_and_wrong_needs(self):
        a = self.studio.report(PM, "one", needs="   ")
        self.assertNotIn("needs", self.studio.store.tables["thread_entries"][a["id"]])
        b = self.studio.report(PM, "two", needs="x" * 500)
        self.assertEqual(len(self.studio.store.tables["thread_entries"][b["id"]]["needs"]), 200)
        with self.assertRaises(studio_mod.ToolError):
            self.studio.report(PM, "three", needs=5)

    def test_a_workers_need_goes_into_its_text_for_the_pm_and_makes_no_card(self):
        entry = self.studio.report(WORKER, "Done\nthe draft", needs="the logo file")
        stored = self.studio.store.tables["thread_entries"][entry["id"]]
        self.assertNotIn("needs", stored)
        self.assertEqual(stored["to"], [PM])
        self.assertTrue(stored["text"].endswith("Needs from Robin: the logo file"))
        self.assertNotIn("report_need", self.kinds())

    def test_thread_view_says_whether_the_need_is_open(self):
        entry = self.studio.report(PM, "Done", needs="Pick")
        row = owner_api.thread_view(self.studio, entry["thread"])["entries"][-1]
        self.assertEqual((row["needs"], row["needs_open"]), ("Pick", True))
        self.studio.robin_dismiss_report(entry["id"])
        self.assertFalse(owner_api.thread_view(self.studio, entry["thread"])["entries"][-1]["needs_open"])


class NeedsClose(Fixture):
    def setUp(self):
        Fixture.setUp(self)
        self.entry = self.studio.report(PM, "Done\nfirst", needs="Pick the ending")["id"]

    def test_answering_closes_it_posts_to_the_author_and_marks_read(self):
        answer = self.studio.robin_answer_report(self.entry, "Ending two.")
        self.assertIsNone(self.studio.report_need(self.entry))
        self.assertNotIn("report_need", self.kinds())
        stored = self.studio.store.tables["thread_entries"][answer["id"]]
        self.assertEqual((stored["from"], stored["to"], stored["reply_to"], stored["kind"]), (ROBIN, [PM], self.entry, "answer"))
        self.assertEqual(self.studio.report_status(self.entry), "answered")
        self.assertIn(self.entry, self.studio.store.tables["report_reads"])

    def test_a_second_answer_conflicts_and_so_does_an_answer_after_changes(self):
        self.studio.robin_answer_report(self.entry, "Ending two.")
        with self.assertRaises(studio_mod.Conflict):
            self.studio.robin_answer_report(self.entry, "Again")
        other = self.studio.report(PM, "Done\nsecond")["id"]
        self.studio.robin_changes(other, "More")
        with self.assertRaises(studio_mod.Conflict):
            self.studio.robin_answer_report(other, "Late")
        with self.assertRaises(studio_mod.ToolError):
            self.studio.robin_answer_report(self.studio.report(PM, "x")["id"], "  ")

    def test_a_report_without_a_need_can_be_answered(self):
        plain = self.studio.report(PM, "Done\nplain")["id"]
        self.studio.robin_answer_report(plain, "Thanks")
        self.assertEqual(self.studio.report_status(plain), "answered")

    def test_dismissing_closes_it_sends_nothing_and_is_idempotent(self):
        before = len(self.studio.store.tables["thread_entries"])
        self.studio.robin_dismiss_report(self.entry)
        self.studio.robin_dismiss_report(self.entry)
        self.assertEqual(len(self.studio.store.tables["thread_entries"]), before)
        self.assertIsNone(self.studio.report_need(self.entry))
        self.assertEqual(self.studio.report_status(self.entry), "read")

    def test_a_newer_report_with_a_need_replaces_it_one_without_leaves_it_open(self):
        self.studio.report(PM, "Done\nno need")
        self.assertEqual(self.studio.report_need(self.entry), "Pick the ending")
        newer = self.studio.report(PM, "Done\nagain", needs="Pick the colour")["id"]
        self.assertIsNone(self.studio.report_need(self.entry))
        self.assertEqual(self.studio.report_need(newer), "Pick the colour")
        self.assertEqual(self.kinds().count("report_need"), 1)

    def test_an_agent_takes_back_what_no_longer_matters(self):
        self.assertEqual([w["asked"] for w in self.studio.asked_of_robin(PM)], ["Pick the ending"])
        with self.assertRaises(studio_mod.ToolError):
            self.studio.take_back(PM, None, " ")
        out = self.studio.take_back(PM, None, "the new footage settled it")
        self.assertEqual((out["taken_back"], out["still_waiting"]), (self.entry, []))
        self.assertIsNone(self.studio.report_need(self.entry))
        self.assertNotIn("report_need", self.kinds())
        line = self.studio.book.replies_to(self.entry)[-1]
        self.assertEqual((line["to"], line["kind"]), ([], "message"), "it tells nobody and wakes nobody")
        with self.assertRaisesRegex(studio_mod.ToolError, "nothing of yours waits"):
            self.studio.take_back(PM, self.entry, "again")
        self.assertEqual(self.studio.robin_changes(self.entry, "Warmer")["kind"], "changes", "he can still answer the report itself")

    def test_a_question_taken_back_cannot_be_answered_and_two_must_be_told_apart(self):
        ask = self.studio.request_decision(PM, "Warm or cool?", ["Warm", "Cool"])["id"]
        with self.assertRaisesRegex(studio_mod.ToolError, ask):
            self.studio.take_back(PM, None, "settled")
        self.studio.take_back(PM, ask, "the grade is chosen")
        self.assertEqual(self.kinds(), ["report_need"])
        with self.assertRaisesRegex(studio_mod.Conflict, "no longer needs"):
            self.studio.robin_decide(ask, 0)
        view = owner_api.thread_view(self.studio, self.studio.book.thread(self.studio.store.tables["thread_entries"][ask]["thread"])["id"])
        self.assertEqual(next(e for e in view["entries"] if e["id"] == ask)["status"], "taken_back")

    def test_a_lead_answers_for_its_workers_and_main_for_nobody_else(self):
        theirs = self.studio.request_decision(WORKER, "Which cover?", ["One", "Two"])["id"]
        self.assertEqual([w["request"] for w in self.studio.asked_of_robin(PM)], [self.entry, theirs])
        self.assertEqual([w["request"] for w in self.studio.asked_of_robin(WORKER)], [theirs])
        self.assertEqual(self.studio.asked_of_robin(MAIN), [])
        with self.assertRaisesRegex(studio_mod.ToolError, "nothing of yours waits"):
            self.studio.take_back(MAIN, self.entry, "settled")
        self.studio.take_back(PM, theirs, "the PM chose one")
        self.assertTrue(self.studio.book.taken_back(theirs))

    def test_an_agent_that_goes_on_is_reminded_of_what_waits(self):
        sent = self.studio.reminded(PM, {"id": "x"})
        self.assertEqual(sent["waits_for_robin"][0]["request"], self.entry)
        self.assertIn("take_back", sent["about_these"])
        self.assertIn(self.entry, launch.asked_brief(self.studio, PM))
        self.studio.robin_dismiss_report(self.entry)
        self.assertEqual(self.studio.reminded(PM, {"id": "x"}), {"id": "x"})
        self.assertEqual(launch.asked_brief(self.studio, PM), "")

    def test_a_retired_agent_or_closed_project_shows_no_need(self):
        self.studio.update(PM, retired=True)
        self.assertIsNone(self.studio.report_need(self.entry))
        self.studio.update(PM, retired=False)
        self.assertEqual(self.studio.report_need(self.entry), "Pick the ending")
        self.studio.store.commit({"worlds": {"w": {**self.studio.store.tables["worlds"]["w"], "closed": True}}})
        self.assertIsNone(self.studio.report_need(self.entry))

    def test_owner_actions_return_their_envelopes(self):
        out = owner_api.answer_report(self.studio, {"entry": self.entry, "text": "Two"})
        self.assertEqual((out["entry"], out["status"]), (self.entry, "answered"))
        again = self.studio.report(PM, "Done", needs="More")["id"]
        out = owner_api.dismiss_report(self.studio, {"entry": again})
        self.assertEqual(out, {"entry": again, "status": "read"})
        with self.assertRaises(studio_mod.ToolError):
            owner_api.dismiss_report(self.studio, {})


class Persistence(Fixture):
    def test_need_answer_and_dismissal_survive_a_reload(self):
        a = self.studio.report(PM, "Done\na", needs="First")["id"]
        self.studio.report(WORKER, "x")
        c = self.studio.report(PM, "Done\nc", needs="Second")["id"]
        self.studio.robin_dismiss_report(c)
        d = self.studio.report(PM, "Done\nd", needs="Third")["id"]
        self.studio.robin_answer_report(d, "ok")
        self.studio.store.close()
        again = build(self.vault)
        self.addCleanup(again.store.close)
        self.assertEqual(again.store.tables["thread_entries"][a].get("needs"), "First")
        self.assertIsNone(again.report_need(a))
        self.assertIsNone(again.report_need(c))
        self.assertIsNone(again.report_need(d))
        self.assertEqual(again.report_status(d), "answered")
        self.assertIn(c, again.store.tables["report_dismissed"])


class Earlier(Fixture):
    def test_reading_the_latest_reads_the_older_ones_but_not_one_that_still_needs_robin(self):
        old = self.studio.report(PM, "First")["id"]
        asks = self.studio.report(PM, "Second", needs="A yes on the budget")["id"]
        new = self.studio.report(PM, "Third")["id"]
        newest = self.studio.report(PM, "Fourth")["id"]
        self.studio.robin_read_report(new, earlier=True)
        self.assertEqual([self.studio.report_status(e) for e in (old, asks, new, newest)], ["read", "unread", "read", "unread"])
        self.assertEqual(self.studio.report_need(asks), "A yes on the budget")


class LastLines(Fixture):
    def test_rooms_carry_the_last_text_as_one_short_plain_line(self):
        room = self.studio.open_room("w", "Cut", [PM], lead=PM)["id"]
        self.assertEqual(self.room(room)["last_text"], "")
        self.studio.robin_post(room, "## **Hello** there\nsecond line")
        self.assertEqual(self.room(room)["last_text"], "Hello there")
        self.studio.robin_post(room, "y" * 400)
        self.assertEqual(len(self.room(room)["last_text"]), 140)

    def room(self, thread):
        return [r for r in self.state()["rooms"] if r["id"] == thread][0]

    def test_desk_last_is_the_newest_entry_of_mains_thread_or_none(self):
        self.assertIsNone(self.state()["desk_last"])
        self.studio.robin_post(self.studio.desk_thread(), "Hi Main")
        entry = self.studio.post(MAIN, self.studio.desk_thread(), "**Morning** Robin", to=[ROBIN])
        last = self.state()["desk_last"]
        self.assertEqual((last["last_seq"], last["last_from"], last["last_text"]), (entry["seq"], MAIN, "Morning Robin"))
        self.assertEqual(last["last_at"], entry["at"])

    def test_takamas_own_line_is_never_the_preview(self):
        desk = self.studio.desk_thread()
        self.studio.post(MAIN, desk, "All quiet", to=[ROBIN])
        self.studio.book.join(desk, studio_mod.HOST_SENDER)
        self.studio.book.post(desk, studio_mod.HOST_SENDER, "Write today's digest", to=[MAIN], kind="message")
        last = self.state()["desk_last"]
        self.assertEqual((last["last_from"], last["last_by"], last["last_text"]), (studio_mod.HOST_SENDER, MAIN, "All quiet"))


if __name__ == "__main__":
    unittest.main()
