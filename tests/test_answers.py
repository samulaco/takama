"""A decision answered in the owner's own words, and reports that are read rather than accepted."""
import unittest

from server import owner_api
from studio import studio as studio_mod
from host_case import only_own_tests
import test_takes
import test_rooms
from test_rooms import DESIGNER, MAIN, PM


@only_own_tests
class SomethingElse(test_rooms.Rooms):
    def test_an_answer_in_robins_own_words_reaches_the_asker(self):
        ask = self.s.request_decision(PM, "Warm or cool grade?", ["Warm", "Cool"])
        answer = self.s.robin_decide(ask["id"], None, "  Neither: try  the dusk plate first. ")
        self.assertEqual(answer["kind"], "answer")
        self.assertEqual(answer["to"], [PM])
        self.assertIsNone(answer["choice"])
        self.assertEqual(answer["reason"], "Neither: try the dusk plate first.")
        text = self.s.book.texts(ask["thread"])[answer["id"]]
        self.assertEqual(text, "In my own words: Neither: try the dusk plate first.")
        self.assertEqual(owner_api.thread_view(self.s, ask["thread"])["entries"][-2]["status"], "answered")
        with self.assertRaises(studio_mod.Conflict):
            self.s.robin_decide(ask["id"], 0)

    def test_no_option_needs_words(self):
        ask = self.s.request_decision(PM, "Warm or cool grade?", ["Warm", "Cool"])
        for reason in (None, "", "   "):
            with self.assertRaises(studio_mod.ToolError):
                self.s.robin_decide(ask["id"], None, reason)
        self.assertEqual(self.s.book.replies_to(ask["id"]), [])

    def test_the_owner_action_takes_no_option(self):
        ask = self.s.request_decision(PM, "Warm or cool grade?", ["Warm", "Cool"])
        answer = owner_api.act(self.s, "decide", {"entry": ask["id"], "reason": "Ask the colourist."},
                               open_terminal=None, adapters={})
        self.assertIsNone(answer["choice"])

    def test_an_option_with_a_reason_says_both(self):
        ask = self.s.request_decision(PM, "Warm or cool grade?", ["Warm", "Cool"])
        answer = self.s.robin_decide(ask["id"], 1, "night scene")
        self.assertEqual((answer["choice"], self.s.book.texts(ask["thread"])[answer["id"]]), (1, "Cool\n\nWhy: night scene"))

    def test_no_action_runs_on_an_own_answer(self):
        seen = []
        self.s.on_decided = lambda record, text: seen.append(text)
        ask = self.s.request_decision(MAIN, "Close Night Ferry?", ["Close it", "Keep it"])
        self.s.robin_decide(ask["id"], None, "Not yet, after the grade.")
        self.assertEqual(seen, [])


@only_own_tests
class SomethingElsePicksNothing(test_takes.Picks):
    def test_a_decision_with_picks_answered_in_own_words_picks_nothing(self):
        decision = self.studio.request_decision("agt_pmlead1", "Which still?", ["The high view", "The low view"],
                                                picks=["1", "2"])
        self.studio.robin_decide(decision["id"], None, "Both are too dark; try again.")
        self.assertEqual([t["status"] for t in self.studio.takes.in_world("portfolio")], ["open", "open"])


@only_own_tests
class Reports(test_rooms.Rooms):
    def setUp(self):
        super().setUp()
        self.s.update(DESIGNER, grant=["Projects/Night Ferry"])

    def test_a_report_is_unread_until_opened_then_read(self):
        report = self.s.report(PM, "## **Grade** done\n\n- warm\n- cool")
        state = owner_api.state(self.s)
        listed = next(r for r in state["reports"] if r["entry"] == report["id"])
        self.assertEqual((listed["status"], listed["title"], listed["world"]), ("unread", "Grade done", "ferry"))
        self.assertEqual(state["reports_unread"], 1)
        self.assertNotIn(report["id"], [n["entry"] for n in state["needs"]], "reports never need Robin")
        self.assertEqual(self.s.robin_read_report(report["id"]), {"entry": report["id"], "status": "read"})
        self.assertEqual(self.s.robin_read_report(report["id"])["status"], "read", "opening again is harmless")
        self.assertEqual(owner_api.state(self.s)["reports_unread"], 0)
        self.assertEqual(self.s.book.replies_to(report["id"]), [], "reading posts nothing to the reporter")
        entry = next(e for e in owner_api.thread_view(self.s, report["thread"])["entries"] if e["id"] == report["id"])
        self.assertEqual(entry["status"], "read")

    def test_asking_for_changes_still_works_and_reads_as_changes(self):
        report = self.s.report(PM, "Grade done.")
        self.s.robin_read_report(report["id"])
        reply = self.s.robin_changes(report["id"], "Cooler shadows.")
        self.assertEqual((reply["kind"], reply["to"]), ("changes", [PM]))
        self.assertEqual(self.s.report_status(report["id"]), "changes")

    def test_an_old_acceptance_reads_as_read(self):
        report = self.s.report(PM, "Grade done.")
        self.s.robin_post(report["thread"], "Accepted.", reply_to=report["id"], kind="acceptance", to=[PM])
        self.assertEqual(self.s.report_status(report["id"]), "read")

    def test_only_reports_can_be_read(self):
        ask = self.s.request_decision(PM, "Warm?", ["Yes", "No"])
        with self.assertRaises(studio_mod.ToolError):
            self.s.robin_read_report(ask["id"])
        with self.assertRaises(studio_mod.ToolError):
            self.s.robin_read_report("evt_nonesuch")

    def test_mark_report_read_is_what_the_hosts_route_calls(self):
        report = self.s.report(PM, "One.")
        self.assertEqual(owner_api.mark_report_read(self.s, {"entry": report["id"]})["status"], "read")
        for body in ({}, {"entry": 3}, None):
            with self.assertRaises(studio_mod.ToolError):
                owner_api.mark_report_read(self.s, body)

    def test_pages_of_fifty_newest_first_per_project_and_for_main(self):
        made = []
        for i in range(55):
            made.append(self.s.report(PM, "Step " + str(i) + " done.")["id"])
        mine = self.s.report(MAIN, "Main's own note.")
        page = owner_api.reports_page(self.s, world="ferry")
        self.assertEqual(len(page["reports"]), 50)
        self.assertTrue(page["more"])
        self.assertEqual(page["unread"], 55)
        self.assertEqual(page["reports"][0]["entry"], made[-1])
        self.assertEqual(page["reports"][0]["text"], "Step 54 done.")
        older = owner_api.reports_page(self.s, world="ferry", before=page["reports"][-1]["entry"])
        self.assertEqual([r["entry"] for r in older["reports"]], list(reversed(made[:5])))
        self.assertFalse(older["more"])
        desk = owner_api.reports_page(self.s, world="desk")
        self.assertEqual([r["entry"] for r in desk["reports"]], [mine["id"]])
        self.assertEqual(len(owner_api.state(self.s)["reports"]), 50, "the state carries one page")
        self.assertEqual(owner_api.state(self.s)["reports_unread"], 56, "and counts every unread one")
        with self.assertRaises(studio_mod.ToolError):
            owner_api.reports_page(self.s, before="evt_nonesuch")
        page = owner_api.act(self.s, "reports", {"world": "ferry", "limit": 3}, open_terminal=None, adapters={})
        self.assertEqual(len(page["reports"]), 3)

    def test_report_titles_lose_their_markdown(self):
        cases = {
            "## **Grade** done": "Grade done",
            "\n\n- `take 2` is *ready*": "take 2 is ready",
            "<details><summary>All the notes</summary>\nbody\n</details>": "All the notes",
            "---\n> 1. See [the plan](Projects/Night Ferry/plan.md)": "See the plan",
            "": "",
        }
        for text, title in cases.items():
            self.assertEqual(owner_api.plain_title(text), title, text)


if __name__ == "__main__":
    unittest.main()
