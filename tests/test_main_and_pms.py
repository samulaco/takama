"""Main and the PMs: Main writes to a PM, never past it to a worker, and answers the owner from the project's records. Offline."""
import json
import re
import time
import unittest

import host as host_mod
import takama_mcp
from studio import launch as launch_mod, studio as studio_mod
from test_ledger import SHAPED, LedgerCase


class MainAndPms(LedgerCase):
    def setUp(self):
        super().setUp()
        (self.vault / "Projects" / "Loose").mkdir(parents=True)
        self.studio.add_world("loose", self.vault / "Projects" / "Loose", name="Loose")

    def pair(self, a, b):
        return self.studio._pair_thread(self.studio.agent(a), self.studio.agent(b))

    def test_main_writes_to_a_pm_and_never_past_it_to_a_worker(self):
        entry = self.studio.post("agt_main", self.pair("agt_main", "agt_pmone"), "The stills come first now.", to=["agt_pmone"])
        self.assertEqual(entry["to"], ["agt_pmone"])
        self.assertEqual(self.studio.assign("agt_main", "agt_pmone", "Run the palette study.")["kind"], "assignment")
        with self.assertRaisesRegex(studio_mod.ToolError, "Write to Portfolio PM instead"):
            self.studio.post("agt_main", self.pair("agt_main", "agt_work"), "Tell them to hurry.", to=["agt_work"])
        with self.assertRaises(studio_mod.ToolError):
            self.studio.assign("agt_main", "agt_work", "Run the palette study.")

    def test_group_says_that_main_wrote_and_what_the_pm_answered(self):
        self.host.group_view(here=True)
        thread = self.pair("agt_main", "agt_pmone")
        self.studio.post("agt_main", thread, "What would you cut first?", to=["agt_pmone"])
        (project,) = self.host.group_view()["since"]["projects"]
        self.assertEqual((project["world"], project["main"]["text"], project["main"]["answer"]), ("portfolio", "What would you cut first?", None))
        self.studio.post("agt_pmone", thread, "The night version.", to=["agt_main"])
        self.assertEqual(self.host.group_view()["since"]["projects"][0]["main"]["answer"], "The night version.")

    def test_main_may_answer_a_pms_own_question(self):
        thread = self.pair("agt_pmone", "agt_main")
        question = self.studio.post("agt_pmone", thread, "Can you copy the brand board in?", to=["agt_main"])
        answer = self.studio.post("agt_main", thread, "Asked Robin on a card.", to=["agt_pmone"], reply_to=question["id"])
        self.assertEqual(answer["to"], ["agt_pmone"])

    def test_main_still_reaches_seats_in_a_project_without_a_pm(self):
        self.studio.register("agt_loose", name="Loose maker", role="worker", world="loose", provider="codex",
                             session="s-loose")
        entry = self.studio.post("agt_main", self.pair("agt_main", "agt_loose"), "One more still.", to=["agt_loose"])
        self.assertEqual(entry["to"], ["agt_loose"])

    def test_a_pm_reports_to_robin_in_its_room_never_up_to_main(self):
        self.studio.update("agt_pmone", parent="agt_main")
        entry = self.studio.report("agt_pmone", "Hero stills done.")
        self.assertEqual(entry["thread"], self.studio.project_room("portfolio"))
        self.assertEqual(entry["to"], [studio_mod.ROBIN])

    def test_main_sits_only_in_the_rooms_of_projects_without_a_pm(self):
        with_pm, without = self.studio.ensure_project_room("portfolio"), self.studio.ensure_project_room("loose")
        self.assertNotIn("agt_main", self.studio.book.thread(with_pm)["participants"])
        self.assertIn("agt_main", self.studio.book.thread(without)["participants"])
        before = self.studio.store.tables.get("thread_entries", {}).copy()
        with self.assertRaisesRegex(studio_mod.ToolError, "project lead"):
            self.studio.robin_post(without, "What first?")
        self.assertEqual(self.studio.store.tables.get("thread_entries", {}), before)
        self.assertEqual(self.studio.robin_post(without, "@Main what first?")["to"], ["agt_main"])
        self.studio.register("agt_pm_loose", name="Loose PM", role="pm", world="loose", provider="codex",
                             session="s-pml")
        self.assertNotIn("agt_main", self.studio.book.thread(without)["participants"], "Main left when the PM came")
        self.assertEqual(self.studio.robin_post(without, "@Main and you?")["to"], ["agt_pm_loose"])

    def test_plain_message_waits_for_a_replacement_after_the_lead_fails(self):
        room = self.studio.ensure_project_room("portfolio")
        before = self.studio.store.tables.get("thread_entries", {}).copy()
        self.studio.update("agt_pmone", failed="fixture")
        with self.assertRaisesRegex(studio_mod.ToolError, "lead is unavailable"):
            self.studio.robin_post(room, "Hold this draft.")
        self.assertEqual(self.studio.store.tables.get("thread_entries", {}), before)
        self.studio.register("agt_replacement", name="Replacement", role="pm", world="portfolio",
                             provider="codex", session="replacement")
        self.assertEqual(self.studio.robin_post(room, "Send this draft.")["to"], ["agt_replacement"])

    def test_an_old_room_with_main_in_it_is_put_right_at_the_next_look(self):
        room = self.studio.ensure_project_room("portfolio")
        self.studio.book.join(room, "agt_main")
        self.studio.ensure_project_room("portfolio")
        self.assertNotIn("agt_main", self.studio.book.thread(room)["participants"])

    def test_project_status_gives_main_the_handoff_ledger_run_and_cards(self):
        self.handoff(SHAPED + "\n## Assumptions\n- Square format, since the brief named none.\n")
        self.tool("agt_pmone", action="add", text="Three hero stills")
        self.tool("agt_pmone", action="add", text="A title card")
        self.tool("agt_pmone", action="update", item="L1", status="done", evidence="Projects/Portfolio/hero.png")
        self.keeper.set_run("portfolio", 8, by="Robin")
        self.studio.request_decision("agt_pmone", "Warm or cool grade?", ["Warm", "Cool"])
        for project in ("portfolio", "Projects/Portfolio"):
            status = self.host.call_tool("agt_main", "project_status", {"project": project})
            facts = status["project"]
            self.assertEqual(facts["pm"]["name"], "Portfolio PM")
            self.assertIn("Square format", facts["handoff"]["text"])
            self.assertEqual(facts["handoff"]["path"], "Projects/Portfolio/TAKAMA/handoff.md")
            self.assertEqual(facts["ledger"]["counts"], {"done": 1, "open": 1})
            self.assertEqual(facts["ledger"]["open"][0]["text"], "A title card")
            self.assertTrue(facts["run"]["on"])
            self.assertEqual([c["title"] for c in facts["cards"]], ["Warm or cool grade?"])
            self.assertIn("ask it in a line", status["say"])

    def test_a_pm_main_proposes_carries_mains_lines_about_its_project(self):
        self.studio.robin_post(self.studio.desk_thread(), "Loose should feel like dusk on a pier.\nUnrelated.")
        result = self.host.call_tool("agt_main", "propose_agent", {"role": "pm", "name": "Loose PM", "world": "loose",
                                                                   "provider": "codex", "task": "Plan six stills."})
        deadline = time.monotonic() + 5
        while self.host.launches.get(result["request"])["status"] == "launching" and time.monotonic() < deadline:
            time.sleep(0.02)
        task = self.host.launches.get(result["request"])["request"]["task"]
        self.assertTrue(task.startswith("Plan six stills."))
        self.assertIn("Robin: Loose should feel like dusk on a pier.", task)
        self.assertNotIn("Unrelated", task)

    def test_without_a_project_main_gets_one_line_for_each(self):
        self.tool("agt_pmone", action="add", text="Three hero stills")
        lines = self.host.call_tool("agt_main", "project_status", {})["projects"]
        self.assertIn("Portfolio PM is", lines["Portfolio"])
        self.assertIn("1 open, 0 done; next: Three hero stills", lines["Portfolio"])
        self.assertIn("no PM", lines["Loose"])

    def test_mains_task_says_whom_it_writes_to(self):
        task = host_mod.MAIN_TASK.format(desk="evt_x")
        for words in ("You may start a message to a PM", "never past the PM to a worker", "Don't retell what a PM said"):
            self.assertIn(words, task)
        self.assertNotIn("daily digest", task)

    def test_nothing_agents_are_told_guesses_how_to_refer_to_the_owner(self):
        told = [host_mod.MAIN_TASK, launch_mod.BRIEF, launch_mod.WORKER_BRIEF, launch_mod.PM_SUPERVISION, json.dumps(takama_mcp.TOOLS)]
        for text in told:
            self.assertIsNone(re.search(r"\b(he|she|him|her|his|hers|himself|herself)\b", text, re.I), text[:60])

    def test_main_orchestrates_and_a_pm_keeps_its_conversation_to_what_matters(self):
        self.assertIn("no project task is done in your conversation", host_mod.MAIN_TASK)
        for words in ("a key question, a key moment", "A result comes with proof", "screenshots of what was built"):
            self.assertIn(words, launch_mod.PM_SUPERVISION)

    def test_what_main_reads_about_every_project_stays_one_short_line_each(self):
        for n in range(12):
            self.tool("agt_pmone", action="add", text="Item %d with a longer description of the work to do" % n)
        lines = self.host.call_tool("agt_main", "project_status", {})["projects"]
        self.assertTrue(all("\n" not in line and len(line) < 400 for line in lines.values()), lines)


if __name__ == "__main__":
    unittest.main()
