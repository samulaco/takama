"""What starts without a card, how seats rest and wake, Main's standing instructions, and a room for every project."""
import unittest

from agents import charter as charter_mod
import host as host_mod
from studio import studio as studio_mod
from host_case import HostCase, RecordingProvider


class CharterTests(HostCase):
    def launch_entries(self):
        return [e for e in self.studio.book.entries(self.studio.desk_thread()) if e["kind"] == "launch"]

    # -- starts without a card ---------------------------------------------------------------------

    def test_main_starts_a_pm_in_an_open_project_without_a_card(self):
        result = self.propose_pm()
        self.assertEqual(result["status"], "launching")
        self.assertEqual(result["no_card"], "pm_in_open_project")
        agent_id = self.host.launches.get(result["request"])["agent"]
        self.assertTrue(self.settle(lambda: (self.studio.agents().get(agent_id) or {}).get("session") == "sess-pm"))
        self.assertEqual(self.launch_entries(), [], "no card was put in front of Robin")
        self.assertTrue(any("no card: PM in an open project" in t for t in self.activity()))
        self.assertEqual(self.host.launches.get(result["request"])["approved_by"], "charter:pm_in_open_project")
        seat = self.studio.agent(agent_id)
        self.assertEqual(seat["preset"], "Project PM")
        self.assertEqual(seat["handoff"], "Projects/Portfolio/TAKAMA/handoff.md")
        brief = self.codex.specs[-1].prompt
        self.assertIn("Your task, set by Main (main), not by Robin:", brief)
        self.assertIn("Projects/Portfolio/TAKAMA/handoff.md", brief)
        self.assertIn("Operations/Personas/Project PM.md", brief)

    def test_a_second_pm_for_a_project_waits_on_a_card(self):
        first = self.propose_pm()
        self.settle(lambda: self.host.launches.get(first["request"])["status"] == "launched")
        second = self.propose_pm(name="Another PM")
        self.assertEqual(second["status"], "proposed")
        self.assertEqual(len(self.launch_entries()), 1)

    def test_a_brand_outside_robins_usual_list_waits_on_a_card(self):
        self.host.charter.providers = {"claude"}
        self.assertEqual(self.propose_pm()["status"], "proposed")

    def test_the_real_charter_leaves_out_hermes(self):
        self.assertEqual(charter_mod.Charter().providers, {"claude", "codex", "gemini"})

    def test_a_brand_left_out_of_the_charter_wakes_only_for_robin(self):
        real = charter_mod.Charter()
        real.providers = {"claude", "codex"}
        seat = {"id": "agt_h", "role": "worker", "world": "w", "provider": "hermes", "stopped": True, "parent": None}
        self.assertFalse(real.may_wake(self.studio, seat)[0], "an agent's message does not wake it")
        self.assertTrue(real.may_wake(self.studio, seat, by_robin=True)[0], "Robin's own message does")

    def test_over_the_limit_a_start_waits_on_a_card(self):
        self.host.charter.live_agents = 1
        self.assertEqual(self.propose_pm()["status"], "proposed")
        self.assertTrue(any("A card instead of an automatic start" in t for t in self.activity()))

    def test_without_the_rule_every_start_waits_on_a_card(self):
        self.host.charter.no_card = set()
        self.assertEqual(self.propose_pm()["status"], "proposed")

    # -- seats rest and wake -----------------------------------------------------------------------

    def seat_writes(self, pm, text):
        """A resting PM hears from its own worker: Main never writes to a PM."""
        if "agt_helper" not in self.studio.agents():
            self.studio.register("agt_helper", name="helper", role="worker", world="portfolio", provider="codex",
                                 session="sess-helper", parent=pm)
        thread = self.studio._pair_thread(self.studio.agent("agt_helper"), self.studio.agent(pm))
        return self.studio.post("agt_helper", thread, text, to=[pm])

    def test_a_resting_pm_wakes_when_a_seat_writes_to_it(self):
        pm = self.started_pm()
        self.studio.update(pm, stopped=True, rest="closed", busy=False)
        starts = len(self.codex.specs)
        self.seat_writes(pm, "Continue the hero section.")
        self.assertTrue(self.settle(lambda: len(self.codex.specs) > starts and not self.studio.agent(pm).get("stopped")))
        spec = self.codex.specs[-1]
        self.assertIn("fresh session of the same seat", spec.prompt)
        self.assertIn("Projects/Portfolio/TAKAMA/handoff.md", spec.prompt)
        seat = self.studio.agent(pm)
        self.assertEqual(seat["grant"], ["Projects/Portfolio"], "same access as before")
        self.assertEqual(seat["preset"], "Project PM")

    def test_a_seat_robin_stopped_wakes_only_for_his_own_message(self):
        pm = self.started_pm()
        self.studio.update(pm, stopped=True, rest="robin", busy=False)
        with self.assertRaises(studio_mod.ToolError) as caught:
            self.seat_writes(pm, "Continue.")
        self.assertIn("only a message from Robin", str(caught.exception))
        starts = len(self.codex.specs)
        room = self.studio.project_room("portfolio")
        self.studio.robin_post(room, "Please carry on.")
        self.assertTrue(self.settle(lambda: len(self.codex.specs) > starts))

    def test_robins_card_answer_wakes_past_the_hourly_limit_but_a_seat_cannot(self):
        pm = self.started_pm()
        self.host.charter.starts_per_hour = 1
        card = self.studio.request_decision(pm, "Continue?", ["Yes", "No"])
        self.studio.update(pm, stopped=True, rest="closed", busy=False)
        starts = len(self.codex.specs)
        with self.assertRaisesRegex(studio_mod.ToolError, "last hour"):
            self.seat_writes(pm, "Carry on.")
        self.assertEqual(len(self.codex.specs), starts)
        self.studio.robin_decide(card["id"], 0)
        self.assertTrue(self.settle(lambda: len(self.codex.specs) > starts and not self.studio.agent(pm).get("stopped")))
        self.assertTrue(any("Hourly start limit bypassed" in line and card["id"] in line for line in self.activity()))

    def test_robins_message_bypasses_the_hourly_limit_but_obeys_live_caps(self):
        pm = self.started_pm()
        self.host.charter.starts_per_hour = 1
        self.host.charter.live_agents = 1
        self.studio.update(pm, stopped=True, rest="closed", busy=False)
        room = self.studio.project_room("portfolio")
        starts = len(self.codex.specs)
        self.studio.robin_post(room, "Please carry on.", to=[pm])
        self.assertEqual(len(self.codex.specs), starts)
        self.assertFalse(any("Hourly start limit bypassed" in line for line in self.activity()))
        self.host.charter.live_agents = 2
        message = self.studio.robin_post(room, "Please continue now.", to=[pm])
        self.assertTrue(self.settle(lambda: len(self.codex.specs) > starts and not self.studio.agent(pm).get("stopped")))
        self.assertTrue(any("Hourly start limit bypassed" in line and message["id"] in line for line in self.activity()))

    def test_a_failed_seat_is_never_woken(self):
        pm = self.started_pm()
        self.studio.update(pm, stopped=True, failed="login expired")
        with self.assertRaises(studio_mod.ToolError) as caught:
            self.seat_writes(pm, "Continue.")
        self.assertIn("failed", str(caught.exception))

    def test_robin_moves_a_resting_seat_to_another_brand_and_it_keeps_its_memory(self):
        pm = self.started_pm()
        claude = RecordingProvider("sess-claude")
        claude.synchronous = True
        self.host.adapters["claude"] = claude
        self.studio.deliverer.providers["claude"] = claude
        with self.assertRaises(studio_mod.Conflict):
            self.host.robin_seat({"agent": pm, "provider": "claude"})
        self.studio.update(pm, busy=True)
        with self.assertRaises(studio_mod.Conflict):
            self.host.robin_seat({"agent": pm, "provider": "claude", "model": "sonnet", "rest": True})
        self.studio.update(pm, busy=False)
        self.host.robin_seat({"agent": pm, "provider": "claude", "model": "sonnet", "rest": True})
        self.assertNotEqual(self.studio.agent(pm).get("rest"), "robin")
        self.seat_writes(pm, "Continue on Claude.")
        self.assertTrue(self.settle(lambda: claude.specs and not self.studio.agent(pm).get("stopped")))
        seat = self.studio.agent(pm)
        self.assertEqual((seat["provider"], seat["model"]), ("claude", "sonnet"))
        self.assertEqual(seat["handoff"], "Projects/Portfolio/TAKAMA/handoff.md")
        self.assertIn("Projects/Portfolio/TAKAMA/handoff.md", claude.specs[-1].prompt)

    def test_a_seat_rests_when_its_context_passes_two_thirds(self):
        pm = self.started_pm()
        self.host.check_context(pm, measure=lambda agent: (100_000, 200_000))
        self.assertFalse(self.studio.agent(pm).get("stopped"), "50%: carries on")
        context = self.studio.agent(pm)["context"]
        self.assertEqual({k: context[k] for k in ("tokens", "window")}, {"tokens": 100_000, "window": 200_000})
        handoff = self.vault / self.studio.agent(pm)["handoff"]
        handoff.parent.mkdir(parents=True, exist_ok=True)
        self.studio.update(pm, handoff_ask={"at": 0, "by": "host"})
        handoff.write_text("state")
        self.host.check_context(pm, measure=lambda agent: (140_000, 200_000))
        seat = self.studio.agent(pm)
        self.assertTrue(seat.get("stopped"))
        self.assertEqual(seat["rest"], "rollover")
        self.assertTrue(any("rested at 70% of its context" in t for t in self.activity()))
        starts = len(self.codex.specs)
        self.seat_writes(pm, "Next part.")
        self.assertTrue(self.settle(lambda: len(self.codex.specs) > starts), "a rolled-over seat wakes like any resting seat")

    def test_long_handoff_gets_a_rewrite_request_once_even_without_context_metrics(self):
        pm = self.started_pm()
        handoff = self.vault / self.studio.agent(pm)["handoff"]
        handoff.parent.mkdir(parents=True, exist_ok=True)
        handoff.write_text("Fact: stale.\n" * 800)
        original = handoff.read_bytes()
        self.host.check_context(pm, measure=lambda _agent: None)
        self.host.check_context(pm, measure=lambda _agent: None)
        thread = self.studio.project_room("portfolio")
        lines = [e["text"] for e in self.studio.book.entries(thread) if e["from"] == studio_mod.HOST_SENDER]
        self.assertEqual(sum("remove stale Fact lines" in text for text in lines), 1)
        self.assertEqual(handoff.read_bytes(), original, "the seat owns its handoff")
        handoff.write_text("Current state")
        self.host.check_context(pm, measure=lambda _agent: None)
        self.assertFalse(self.studio.agent(pm).get("handoff_oversize"))

    def test_read_tracks_a_seat_and_thread_and_can_request_history(self):
        pm = self.started_pm()
        desk = self.studio.desk_thread()
        project = self.studio.project_room("portfolio")
        old = [self.studio.robin_post(desk, "Message " + str(i))["id"] for i in range(15)]
        call = self.host.call_tool
        self.assertEqual([e["id"] for e in call("agt_main", "read", {"thread": desk})], old[-12:])
        self.assertEqual(call("agt_main", "read", {"thread": desk}), [])
        latest = self.studio.robin_post(desk, "New")["id"]
        self.assertEqual([e["id"] for e in call("agt_main", "read", {"thread": desk})], [latest])
        self.assertEqual([e["id"] for e in call("agt_main", "read", {"thread": desk, "history": True})], old + [latest])
        isolated = self.studio.robin_post(project, "For the PM")["id"]
        self.assertIn(isolated, [e["id"] for e in call(pm, "read", {"thread": project})])
        with self.assertRaises(studio_mod.ToolError):
            call("agt_main", "read", {"thread": project, "history": True})
        self.studio.book.join(project, "agt_main")
        self.assertIn(isolated, [e["id"] for e in call("agt_main", "read", {"thread": project})])
        self.assertEqual(call(pm, "read", {"thread": project}), [])

    def test_mains_task_checks_the_project_look_and_missing_brief_inputs(self):
        task = host_mod.MAIN_TASK.format(desk=self.studio.desk_thread())
        self.assertIn("Before writing a PM's brief, check the project's root Look.md", task)
        self.assertIn("state in one line which look sheet or named visual reference", task)
        self.assertIn("no look, ask Robin for visual direction first", task)
        self.assertIn("Refuse a brief with unfilled [...] placeholders in one line", task)

    # -- Main's memory -----------------------------------------------------------------------------

    def test_main_proposes_a_standing_instruction_and_only_robins_ok_saves_it(self):
        entry = self.host.call_tool("agt_main", "remember", {"rule": "Answer status questions in bullet points."})
        standing = self.vault / studio_mod.STANDING
        self.assertFalse(standing.exists())
        self.studio.robin_decide(entry["id"], studio_mod.SAVE_RULE)
        self.assertIn("Answer status questions in bullet points.", standing.read_text())
        other = self.host.call_tool("agt_main", "remember", {"rule": "Never use emoji."})
        self.studio.robin_decide(other["id"], studio_mod.SKIP_RULE)
        self.assertNotIn("emoji", standing.read_text())

    def test_only_main_proposes_standing_instructions(self):
        pm = self.started_pm()
        with self.assertRaises(studio_mod.ToolError):
            self.studio.remember(pm, "Be terse.")

    def test_main_writes_only_its_own_memory_folder(self):
        main_codex = RecordingProvider("sess-main")
        main_codex.synchronous = True
        self.host.adapters["codex"] = main_codex
        self.studio.update("agt_main", stopped=True, rest="closed")
        self.host._launch_main("agt_main", "codex", main_codex, None)
        seat = self.studio.agent("agt_main")
        self.assertEqual(seat["grant"], [host_mod.MAIN_MEMORY])
        self.assertEqual(seat["handoff"], host_mod.MAIN_MEMORY + "/handoff.md")
        self.assertIn(studio_mod.STANDING, main_codex.specs[-1].prompt)

    # -- rooms -------------------------------------------------------------------------------------

    def test_project_message_waits_for_a_pm_unless_main_is_named(self):
        room = self.studio.ensure_project_room("portfolio")
        record = self.studio.book.thread(room)
        self.assertIn("agt_main", record["participants"])
        self.assertIsNone(record.get("lead"))
        with self.assertRaisesRegex(studio_mod.ToolError, "project lead"):
            self.studio.robin_post(room, "What should we do first?")
        entry = self.studio.robin_post(room, "@Main what should we do first?")
        self.assertEqual(entry.get("to"), ["agt_main"], "no PM yet: Main can propose one")
        pm = self.started_pm()
        self.assertEqual(self.studio.book.thread(room)["lead"], pm)
        entry = self.studio.robin_post(room, "Start with the hero section.")
        self.assertEqual(entry.get("to"), [pm], "the PM leads the room; Main is not woken")
        self.assertNotIn("agt_main", self.studio.book.thread(room)["participants"])
        entry = self.studio.robin_post(room, "@Main what do you think?")
        self.assertEqual(entry.get("to"), [pm])

    # -- projects from a template ------------------------------------------------------------------

    def test_main_starts_a_new_project_from_a_template_and_its_pm_without_a_card(self):
        result = self.host.call_tool("agt_main", "propose_project", {"name": "Night Swim", "about": "A short film.",
                                                                    "template": "film", "provider": "codex"})
        self.assertTrue((self.vault / "Projects" / "Night Swim" / "Night Swim.md").exists())
        self.assertIsNotNone(self.studio.project_room(result["world"]))
        self.assertEqual(result["lead"]["status"], "launching")
        self.assertTrue(any("from the film template (no card" in t for t in self.activity()))
        self.assertEqual(self.launch_entries(), [])

    def test_a_new_project_needs_a_known_template(self):
        with self.assertRaises(studio_mod.ToolError) as caught:
            self.host.call_tool("agt_main", "propose_project", {"name": "X", "template": "nope", "provider": "codex"})
        self.assertIn("film", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
