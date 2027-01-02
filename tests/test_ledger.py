"""Running for days: the ledger, the run charter, continues, handoffs at a task boundary and usage limits. Offline."""
import json
import os
import time
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import host as host_mod
from studio import launch
from studio import ledger as ledger_mod
from agents import packets
from studio import studio as studio_mod
import takama_mcp
from host_case import HostCase

SHAPED = "## Goal\nHero section.\n\n## Next\n- L1\n\n## Evidence\n- Projects/Portfolio/hero.png\n"


class LedgerCase(HostCase):
    projects = ("Portfolio", "Other")

    def setUp(self):
        super().setUp()
        self.keeper = self.host.keeper
        self.now = [2_000_000_000.0]
        self.keeper.clock = lambda: self.now[0]

    def add_seats(self):
        super().add_seats()
        self.studio.register("agt_pmone", name="Portfolio PM", role="pm", world="portfolio", provider="codex",
                             session="s-pm", handoff="Projects/Portfolio/TAKAMA/handoff.md")
        self.studio.register("agt_work", name="Maker", role="worker", world="portfolio", provider="codex",
                             session="s-wk", parent="agt_pmone")
        self.studio.register("agt_pmtwo", name="Other PM", role="pm", world="other", provider="codex", session="s-pm2")

    def tool(self, agent, **args):
        return self.host.call_tool(agent, "ledger", args)

    def host_lines(self, thread):
        return [e for e in self.studio.book.entries(thread) if e["from"] == studio_mod.HOST_SENDER]

    def handoff(self, text):
        path = self.vault / "Projects" / "Portfolio" / "TAKAMA" / "handoff.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path


# -- the ledger ------------------------------------------------------------------------------------

class TheLedger(LedgerCase):
    def test_a_pm_adds_and_judges_and_a_worker_marks_ready_with_evidence(self):
        item = self.tool("agt_pmone", action="add", text="Three hero stills, square")
        self.assertEqual((item["id"], item["status"]), ("L1", "open"))
        with self.assertRaises(studio_mod.ToolError):
            self.tool("agt_work", action="add", text="My own idea")
        self.assertEqual(self.tool("agt_work", action="update", item="L1", status="doing")["status"], "doing")
        with self.assertRaises(studio_mod.ToolError) as ctx:
            self.tool("agt_work", action="update", item="L1", status="ready")
        self.assertIn("evidence", str(ctx.exception))
        with self.assertRaises(studio_mod.ToolError):
            self.tool("agt_work", action="update", item="L1", status="done", evidence="x.png")
        self.tool("agt_work", action="update", item="L1", status="ready", evidence="Projects/Portfolio/hero.png")
        done = self.tool("agt_pmone", action="update", item="L1", status="done")
        self.assertEqual((done["status"], done["evidence"]), ("done", "Projects/Portfolio/hero.png"))
        with self.assertRaises(studio_mod.ToolError):
            self.tool("agt_pmone", action="update", item="L1", status="open")

    def test_a_seat_keeps_only_its_own_projects_ledger_and_main_names_one(self):
        with self.assertRaises(studio_mod.ToolError):
            self.tool("agt_pmone", action="read", world="other")
        with self.assertRaises(studio_mod.ToolError):
            self.tool("agt_main", action="read")
        self.tool("agt_main", action="add", world="other", text="Draft the outline")
        self.assertEqual([i["text"] for i in self.tool("agt_pmtwo", action="read")["open"]], ["Draft the outline"])
        self.assertEqual(self.tool("agt_pmone", action="read")["open"], [])

    def test_what_a_seat_loads_stays_bounded(self):
        for n in range(12):
            self.tool("agt_pmone", action="add", text="Item number " + str(n))
            self.tool("agt_pmone", action="update", item="L" + str(n + 1), status="done", evidence="f" + str(n))
        view = self.tool("agt_pmone", action="read")
        self.assertEqual((len(view["open"]), len(view["recent_done"]), view["counts"]["done"]), (0, 5, 12))
        self.assertEqual([i["id"] for i in view["recent_done"]], ["L8", "L9", "L10", "L11", "L12"])

    def test_at_most_thirty_open_items(self):
        for n in range(ledger_mod.OPEN_CAP):
            self.tool("agt_pmone", action="add", text="Item number " + str(n))
        with self.assertRaises(studio_mod.ToolError) as ctx:
            self.tool("agt_pmone", action="add", text="One too many")
        self.assertIn("30 open items", str(ctx.exception))

    def test_the_ledger_is_mirrored_in_the_project_for_people_and_tools(self):
        self.tool("agt_pmone", action="add", text="Three hero stills")
        data = json.loads((self.vault / "Projects" / "Portfolio" / "TAKAMA" / "ledger.json").read_text())
        self.assertEqual([i["id"] for i in data["open"]], ["L1"])
        self.assertIn("Kept by TAKAMA", data["note"])

    def test_the_mirror_never_writes_through_a_link(self):
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        folder = self.vault / "Projects" / "Portfolio" / "TAKAMA"
        if folder.exists():
            folder.rename(folder.with_name("TAKAMA-before"))
        folder.symlink_to(outside)
        self.tool("agt_pmone", action="add", text="Three hero stills")
        self.assertEqual(list(outside.iterdir()), [])
        self.assertTrue(any("could not write the ledger file" in t for t in self.activity()))

    def test_robins_own_actions(self):
        self.host.robin_studio("ledger_add", {"world": "portfolio", "text": "Pick the hero"})
        self.host.robin_studio("ledger_update", {"world": "portfolio", "item": "L1", "status": "done"})
        self.assertEqual(self.host.robin_studio("ledger", {"world": "portfolio"})["counts"]["done"], 1)

    def test_the_tools_are_listed_by_role(self):
        names = {t["name"] for t in takama_mcp.TOOLS}
        self.assertTrue({"ledger", "propose_run"} <= names)
        self.assertIn("ledger", host_mod.TOOLS)


# -- the run charter -------------------------------------------------------------------------------

class RunCharter(LedgerCase):
    def test_a_pm_asks_robin_and_his_yes_starts_the_run(self):
        with self.assertRaises(studio_mod.ToolError):
            self.host.call_tool("agt_pmone", "propose_run", {"hours": 48})
        self.tool("agt_pmone", action="add", text="Three hero stills")
        asked = self.host.call_tool("agt_pmone", "propose_run", {"hours": 48, "why": "the hero set"})
        card = self.store.tables["thread_entries"][asked["asked"]]
        self.assertEqual(card["options"], [ledger_mod.RUN_YES, ledger_mod.RUN_NO])
        self.assertIsNone(self.keeper.run("portfolio"))
        self.studio.robin_decide(card["id"], 0)
        run = self.keeper.run_view("portfolio")
        self.assertEqual((run["on"], run["hours"], run["by"]), (True, 48.0, "Robin"))

    def test_no_means_no_run_and_a_workers_or_strangers_card_does_nothing(self):
        self.tool("agt_pmone", action="add", text="Three hero stills")
        asked = self.host.call_tool("agt_pmone", "propose_run", {"hours": 4})
        self.studio.robin_decide(asked["asked"], 1)
        self.assertIsNone(self.keeper.run("portfolio"))
        with self.assertRaises(studio_mod.ToolError):
            self.host.call_tool("agt_work", "propose_run", {"hours": 4})
        forged = {"id": "evt_x", "from": "agt_pmtwo", "run_request": {"world": "portfolio", "hours": 4}}
        self.keeper.run_decided(forged, ledger_mod.RUN_YES)
        self.assertIsNone(self.keeper.run("portfolio"), "another project's PM cannot start this one's run")

    def test_hours_are_checked_and_robin_can_stop_it(self):
        with self.assertRaises(studio_mod.ToolError):
            self.host.robin_studio("run_set", {"world": "portfolio", "hours": 500})
        self.host.robin_studio("run_set", {"world": "portfolio", "hours": 2})
        self.assertTrue(self.keeper.running("portfolio"))
        self.host.robin_studio("run_stop", {"world": "portfolio"})
        self.assertFalse(self.keeper.running("portfolio"))

    def test_robin_starting_a_run_settles_the_pms_card_and_a_late_yes_keeps_the_clock(self):
        self.tool("agt_pmone", action="add", text="Three hero stills")
        asked = self.host.call_tool("agt_pmone", "propose_run", {"hours": 4})
        self.host.robin_studio("run_set", {"world": "portfolio", "hours": 4})
        until = self.keeper.run("portfolio")["until"]
        replies = self.studio.book.replies_to(asked["asked"])
        self.assertEqual(len(replies), 1)
        self.assertEqual(replies[0]["from"], studio_mod.HOST_SENDER)
        self.keeper.run_decided(self.store.tables["thread_entries"][asked["asked"]], ledger_mod.RUN_YES)
        self.assertEqual(self.keeper.run("portfolio")["until"], until, "a settled card changes nothing")

    def test_no_card_while_a_run_is_on_and_a_yes_never_restarts_it(self):
        self.tool("agt_pmone", action="add", text="Three hero stills")
        asked = self.host.call_tool("agt_pmone", "propose_run", {"hours": 4})
        self.keeper.set_run("portfolio", 4, by="Robin")
        with self.assertRaises(studio_mod.ToolError) as caught:
            self.host.call_tool("agt_pmone", "propose_run", {"hours": 4})
        self.assertIn("already on", str(caught.exception))
        until = self.keeper.run("portfolio")["until"]
        self.store.commit({"run_confirmations": {asked["asked"]: None}})
        self.keeper.run_decided({**self.store.tables["thread_entries"][asked["asked"]]}, ledger_mod.RUN_YES)
        self.assertEqual(self.keeper.run("portfolio")["until"], until)


# -- continues -------------------------------------------------------------------------------------

class Continues(LedgerCase):
    def setUp(self):
        super().setUp()
        self.tool("agt_pmone", action="add", text="Three hero stills")
        self.tool("agt_pmone", action="add", text="A title card")
        self.keeper.set_run("portfolio", 48, by="Robin")
        self.room = self.studio.ensure_project_room("portfolio")
        self.store.commit({"agent_turns": {"agt_pmone": []}})

    def continues(self):
        return [e for e in self.host_lines(self.room) if e["text"].startswith("Continue from the ledger")]

    def test_a_quiet_pm_is_continued_from_the_ledger_on_a_fresh_chain(self):
        self.assertEqual(self.keeper.tick(force=True), ["portfolio"])
        (line,) = self.continues()
        self.assertEqual(line["to"], ["agt_pmone"])
        self.assertIn("L1 (open): Three hero stills", line["text"])
        self.assertIn("Wake routine", line["text"])
        self.assertEqual(line["hop"], 0)
        self.assertEqual(self.keeper.tick(force=True), [], "not again until it has been quiet a while")
        self.now[0] += ledger_mod.NUDGE_MINUTES * 60 + 1
        self.assertEqual(self.keeper.tick(force=True), ["portfolio"])
        first, second = self.continues()
        self.assertNotEqual(first["cause"], second["cause"], "each continue starts its own chain")

    def test_it_waits_for_a_working_held_or_self_scheduled_pm(self):
        cases = [("busy", {"busy": True}), ("paused", {"paused": "loop limit"}), ("held", {"held_uncertain": True}),
                 ("stopped by Robin", {"stopped": True, "rest": "robin"})]
        for label, changes in cases:
            before = self.studio.agent("agt_pmone")
            self.studio.update("agt_pmone", **changes)
            self.assertEqual(self.keeper.tick(force=True), [], label)
            self.studio.update("agt_pmone", **{k: before.get(k) for k in changes})
        self.studio.turns["agt_pmone"] = "2033-05-18T03:33:20+00:00"
        self.assertEqual(self.keeper.why_not("portfolio"), "its PM is working", "in a turn that only the host knows of")
        del self.studio.turns["agt_pmone"]
        self.studio.wake_me("agt_pmone", 30, "check the renders")
        self.assertEqual(self.keeper.why_not("portfolio"), "its PM set its own wake-up")
        self.store.commit({"timers": {"agt_pmone": None}, "agent_turns": {"agt_pmone": [self.now[0] - 60]}})
        self.assertEqual(self.keeper.why_not("portfolio"), "its PM worked recently")
        self.now[0] += ledger_mod.NUDGE_MINUTES * 60
        self.assertIsNone(self.keeper.why_not("portfolio"))

    def test_nothing_open_no_run_or_an_ended_run_means_no_continue(self):
        self.tool("agt_pmone", action="update", item="L1", status="done", evidence="a.png")
        self.tool("agt_pmone", action="update", item="L2", status="dropped")
        self.assertEqual(self.keeper.why_not("portfolio"), "nothing open in the ledger")
        self.tool("agt_pmone", action="add", text="Another")
        self.now[0] += 49 * 3600
        self.assertEqual(self.keeper.tick(force=True), [])
        self.keeper.tick(force=True)
        self.assertEqual(sum("run charter for this project ended" in t for t in self.activity()), 1, "said once")
        self.assertEqual(self.keeper.why_not("other"), "no run charter")

    def test_the_daily_continues_are_capped(self):
        self.keeper.nudges_per_day = 2
        for _ in range(3):
            self.keeper.tick(force=True)
            self.now[0] += ledger_mod.NUDGE_MINUTES * 60 + 1
        self.assertEqual(len(self.continues()), 2)
        self.assertEqual(self.keeper.why_not("portfolio"), "today's continues are used")

    def test_a_resting_pm_is_woken(self):
        woken = []
        self.studio.waker = lambda agent_id, **kw: (woken.append(agent_id), (True, None))[1]
        self.studio.update("agt_pmone", stopped=True, rest="rollover")
        self.assertEqual(self.keeper.tick(force=True), ["portfolio"])
        self.assertEqual(woken, ["agt_pmone"])


# -- the task boundary -----------------------------------------------------------------------------

class Boundary(LedgerCase):
    def test_a_finished_item_past_the_boundary_asks_for_the_handoff_and_rests_once_written(self):
        path = self.handoff("Old free-form notes from last week.\n")
        self.studio.update("agt_pmone", context={"tokens": 100_000, "window": 200_000, "measured_at": 0})
        self.tool("agt_pmone", action="add", text="Three hero stills")
        self.tool("agt_pmone", action="update", item="L1", status="done", evidence="hero.png")
        ask = self.studio.agent("agt_pmone")["handoff_ask"]
        self.assertTrue(ask["boundary"])
        archive = (path.parent / "handoff-archive.md").read_text()
        self.assertIn("Old free-form notes from last week.", archive)
        self.assertIn("before a task boundary", archive)
        lines = [e["text"] for e in self.host_lines(self.studio.project_room("portfolio"))]
        self.assertTrue(any(t.startswith("You finished a ledger item") for t in lines))
        self.host.check_context("agt_pmone", measure=lambda agent: (100_000, 200_000))
        self.assertTrue(self.studio.agent("agt_pmone")["handoff_ask"], "a boundary ask survives below the 60% line")
        time.sleep(0.01)
        path.write_text(SHAPED)
        os.utime(path, (ask["at"] + 1, ask["at"] + 1))
        self.host.check_handoff_waits()
        seat = self.studio.agent("agt_pmone")
        self.assertEqual((seat.get("stopped"), seat.get("rest")), (True, "rollover"))

    def test_below_the_boundary_nothing_is_asked(self):
        self.handoff(SHAPED)
        self.studio.update("agt_pmone", context={"tokens": 40_000, "window": 200_000, "measured_at": 0})
        self.tool("agt_pmone", action="add", text="Three hero stills")
        self.tool("agt_pmone", action="update", item="L1", status="done", evidence="hero.png")
        self.assertIsNone(self.studio.agent("agt_pmone").get("handoff_ask"))

    def test_a_fresh_session_is_measured_mid_turn(self):
        self.handoff(SHAPED)
        self.assertIsNone(self.studio.agent("agt_pmone").get("context"))
        self.assertTrue(self.host.at_task_boundary("agt_pmone", measure=lambda agent: (100_000, 200_000)))
        self.assertTrue(self.studio.agent("agt_pmone")["handoff_ask"]["boundary"])

    def test_the_reading_now_wins_over_the_last_turns(self):
        self.handoff(SHAPED)
        self.studio.update("agt_pmone", context={"tokens": 100_000, "window": 200_000, "measured_at": 0})
        self.assertFalse(self.host.at_task_boundary("agt_pmone", measure=lambda agent: (40_000, 200_000)))
        self.assertTrue(self.host.at_task_boundary("agt_pmone", measure=lambda agent: None))
        self.assertTrue(self.studio.agent("agt_pmone")["handoff_ask"], "no log to read: the last turn's reading counts")


# -- the handoff's shape ---------------------------------------------------------------------------

class HandoffShape(LedgerCase):
    def test_the_shape_check(self):
        rel = "Projects/Portfolio/TAKAMA/handoff.md"
        self.assertIsNone(packets.handoff_shape_problem(self.vault, rel), "no file yet is no problem")
        self.handoff(SHAPED)
        self.assertIsNone(packets.handoff_shape_problem(self.vault, rel))
        self.handoff("Just notes")
        self.assertEqual(packets.handoff_shape_problem(self.vault, rel), "it has no ## Goal or ## Next section")
        self.handoff("## Goal\nx\n## Next\n" + "".join("- step " + str(n) + "\n" for n in range(7)))
        self.assertEqual(packets.handoff_shape_problem(self.vault, rel), "its Next list has 7 items (at most 5)")

    def test_the_headings_the_shape_text_asks_for_pass(self):
        rel = "Projects/Portfolio/TAKAMA/handoff.md"
        headings = ["Goal", "Done since last", "Next (at most 5 items)", "Decisions", "Evidence (paths)"]
        for h in headings:
            self.assertIn("## " + h, packets.HANDOFF_SHAPE)
        text = "".join("## " + h + "\n- one line\n\n" for h in headings)
        self.handoff(text)
        self.assertIsNone(packets.handoff_shape_problem(self.vault, rel))
        self.handoff(text.replace("- one line\n\n## Decisions", "- a\n- b\n- c\n- d\n- e\n- f\n\n## Decisions"))
        self.assertEqual(packets.handoff_shape_problem(self.vault, rel), "its Next list has 6 items (at most 5)")

    def test_an_unshaped_handoff_is_archived_and_a_rewrite_asked_once(self):
        path = self.handoff("Trial 1 notes\nTrial 2 notes\n")
        self.host.check_context("agt_pmone", measure=lambda _agent: None)
        self.host.check_context("agt_pmone", measure=lambda _agent: None)
        room = self.studio.project_room("portfolio")
        asks = [e for e in self.host_lines(room) if "## Goal" in e["text"]]
        self.assertEqual(len(asks), 1)
        self.assertIn("Trial 2 notes", (path.parent / "handoff-archive.md").read_text())
        self.assertTrue(any("no ## Goal or ## Next section" in t for t in self.activity()))

    def test_the_same_handoff_is_archived_once(self):
        path = self.handoff(SHAPED)
        agent = self.studio.agent("agt_pmone")
        self.assertTrue(self.host.archive_handoff(agent, "an update"))
        self.assertIsNone(self.host.archive_handoff(agent, "an update"))
        self.assertEqual((path.parent / "handoff-archive.md").read_text().count("## Goal"), 1)


# -- usage limits ----------------------------------------------------------------------------------

class Cooldowns(LedgerCase):
    def test_reading_the_wait_from_the_error(self):
        self.assertEqual(ledger_mod.cooldown_for("You've hit your usage limit. Try again in 37 minutes."), 37 * 60)
        self.assertEqual(ledger_mod.cooldown_for("Rate limit reached; try again in 2 hours"), 2 * 3600)
        self.assertEqual(ledger_mod.cooldown_for("429 Too Many Requests"), ledger_mod.COOLDOWN_DEFAULT)
        self.assertEqual(ledger_mod.cooldown_for("usage limit, try again in 10 seconds"), ledger_mod.COOLDOWN_MIN)
        at = ledger_mod.cooldown_for("Claude usage limit reached. Your limit will reset at 3pm.")
        self.assertTrue(ledger_mod.COOLDOWN_MIN <= at <= 24 * 3600)
        # The words the two commands use
        noon = datetime(2026, 12, 15, 12, 0, tzinfo=ZoneInfo("America/New_York")).timestamp()
        self.assertEqual(ledger_mod.cooldown_for("You've hit your 5-hour limit · resets 5:50pm (America/Los_Angeles)", now=noon),
                         8 * 3600 + 50 * 60 + 60)
        codex = ledger_mod.cooldown_for("codex exec failed: You’ve hit your usage limit. Upgrade to Pro (https://chatgpt.com/explore/"
                                        "pro), visit https://chatgpt.com/settings/usage to purchase more credits or try again at 9:20 PM.")
        self.assertNotIn(codex, (None, ledger_mod.COOLDOWN_DEFAULT))
        self.assertIsNotNone(ledger_mod.cooldown_for("You've hit your weekly limit · resets 5pm (Nowhere/Atall)"))
        for error in ("OAuth token expired: please log in again", "Your credit balance is too low",
                      "API Error: 500 internal server error", None, ""):
            self.assertIsNone(ledger_mod.cooldown_for(error), error)

    def test_a_usage_limit_pauses_the_seat_and_the_host_lifts_it(self):
        self.studio.turn_ended("agt_pmone", error="You've hit your usage limit. Try again in 30 minutes.")
        seat = self.studio.agent("agt_pmone")
        self.assertFalse(seat.get("failed"), "a usage limit is not a failure")
        self.assertTrue(seat["paused"].startswith("usage limit until "))
        self.assertTrue(any("usage limit; it waits until" in t for t in self.activity()))
        self.keeper.clock = time.time
        self.assertEqual(self.keeper.lift_cooldowns(), [])
        self.assertEqual(self.keeper.lift_cooldowns(now=time.time() + 31 * 60), ["agt_pmone"])
        seat = self.studio.agent("agt_pmone")
        self.assertIsNone(seat.get("paused"))
        self.assertIsNone(seat.get("cooldown"))
        said = self.studio.book.entries(self.studio.project_room("portfolio"))[-1]
        self.assertEqual((said["from"], said["to"]), (studio_mod.HOST_SENDER, ["agt_pmone"]), "the turn it cut off goes on")

    def test_the_resident_is_not_asked_to_go_on(self):
        from agents import resident_home
        self.studio.register(resident_home.AGENT, name="Hotaru", role="pm", world="other", provider="codex", session="s-h")
        self.studio.turn_ended(resident_home.AGENT, error="You've hit your usage limit. Try again in 30 minutes.")
        before = len(self.host_lines(self.studio.project_room("other")))
        self.assertEqual(self.keeper.lift_cooldowns(now=time.time() + 31 * 60), [resident_home.AGENT])
        self.assertEqual(len(self.host_lines(self.studio.project_room("other"))), before)

    def test_another_provider_error_still_fails_the_seat(self):
        self.studio.turn_ended("agt_pmone", error="OAuth token expired: please log in again")
        self.assertTrue(self.studio.agent("agt_pmone").get("failed"))


# -- waking ----------------------------------------------------------------------------------------

class Wake(LedgerCase):
    def test_the_wake_routine_is_in_every_wake(self):
        self.assertIn("read the project's ledger with the ledger tool", launch.WAKE_TASK)
        self.assertIn("open one result your handoff claims", launch.WAKE_TASK)


if __name__ == "__main__":
    unittest.main()
