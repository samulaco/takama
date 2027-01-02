"""Status lines, stuck workers, and a PM supervising its project's workers. Offline: fake adapters, a fake clock."""
import json
import unittest
import urllib.error
import urllib.request

from studio import studio as studio_mod
import takama_mcp
from agents import workers as workers_mod
from test_main_start import _HostCase
from host_case import HostCase, RecordingProvider


class Clocked(HostCase):
    """Two projects and no seats yet, over a fake Codex and Claude, with the supervisor on a fake clock."""
    projects = ("Portfolio", "Other")
    real_path = True

    def setUp(self):
        super().setUp()
        self.host.charter.starts_per_hour = 50
        self.now = [1_000_000.0]
        self.sup = self.host.workers
        self.sup.clock = lambda: self.now[0]

    def make_adapters(self):
        self.claude = RecordingProvider("sess-claude")
        return {**super().make_adapters(), "claude": self.claude}

    def add_seats(self):
        pass

    def tick(self, seconds=0):
        self.now[0] += seconds
        self.sup.tick()


class SupervisionCase(Clocked):
    """A PM with workers in two projects, and Main."""

    def setUp(self):
        super().setUp()
        self.pm = self.seat("agt_pmone", "Portfolio PM", "pm", "portfolio", provider="claude")
        self.w1 = self.seat("agt_work1", "Maker A", "worker", "portfolio", parent="agt_pmone", preset="Image Maker")
        self.w2 = self.seat("agt_work2", "Maker B", "worker", "portfolio", parent="agt_pmone")
        self.pm2 = self.seat("agt_pmtwo", "Other PM", "pm", "other", provider="claude")
        self.other = self.seat("agt_othr1", "Other Maker", "worker", "other", parent="agt_pmtwo")
        self.main = self.seat("agt_main", "Main", "main", "desk", provider="claude")

    def seat(self, agent_id, name, role, world, *, provider="codex", parent=None, preset=None):
        self.studio.register(agent_id, name=name, role=role, world=world, provider=provider, session="s-" + agent_id,
                             parent=parent, cwd=str(self.vault), preset=preset)
        return self.studio.update(agent_id, grant=["Projects/" + ("Portfolio" if world == "portfolio" else "Other")
                                                   + "/Exploration/" + name], busy=False)

    def call(self, agent_id, name, **args):
        return self.host.call_tool(agent_id, name, args)

    def refused(self, agent_id, name, expect, **args):
        with self.assertRaises((studio_mod.ToolError, studio_mod.Conflict)) as caught:
            self.call(agent_id, name, **args)
        self.assertIn(expect, str(caught.exception))

    def pair_texts(self, a, b):
        thread = self.studio._pair_thread(self.studio.agent(a), self.studio.agent(b))
        return list(self.studio.book.texts(thread).values())


# -- status lines ----------------------------------------------------------------------------------

class StatusLines(SupervisionCase):
    def test_a_worker_sends_a_status_line_and_the_host_keeps_the_latest_with_its_age(self):
        self.call("agt_work1", "status", kind="working", text="reading the brief")
        self.call("agt_work1", "status", kind="working", text="  first sketch\n  done  ")
        self.now[0] += 90
        row = next(w for w in self.sup.view("portfolio") if w["id"] == "agt_work1")
        self.assertEqual((row["status"]["kind"], row["status"]["text"], row["status"]["age_s"]),
                         ("working", "first sketch done", 90))
        self.assertEqual(set(row), {"id", "name", "role", "provider", "model", "state", "status", "stuck", "cost"})
        self.assertEqual(row["role"], "Image Maker")
        self.assertIsNone(next(w for w in self.sup.view("portfolio") if w["id"] == "agt_work2")["status"])

    def test_a_status_line_is_one_short_line_of_a_known_kind(self):
        self.refused("agt_work1", "status", "status kind is one of", kind="chatting", text="hello")
        self.refused("agt_work1", "status", "one short line", kind="working", text="  ")
        self.call("agt_work1", "status", kind="blocked", text="x" * 900)
        self.assertEqual(len(self.sup.status_of("agt_work1")["text"]), workers_mod.STATUS_MAX)
        self.call("agt_work1", "status", kind="done", text="`Projects/Portfolio/a.png`\nline 2\nline 3\nline 4\nline 5")
        self.assertEqual(self.sup.status_of("agt_work1")["text"].count("\n"), 3, "paths plus a three-line summary")

    def test_only_a_worker_sends_status(self):
        self.refused("agt_pmone", "status", "a worker's tool", kind="working", text="x")
        self.refused("agt_main", "status", "a worker's tool", kind="working", text="x")

    def test_blocked_and_failed_reach_the_pm_and_working_does_not(self):
        self.call("agt_work1", "status", kind="working", text="starting")
        self.assertEqual(self.pair_texts("agt_work1", "agt_pmone"), [])
        self.call("agt_work1", "status", kind="blocked", text="needs a reference image")
        self.assertIn("blocked: needs a reference image", " ".join(self.pair_texts("agt_work1", "agt_pmone")))

    def test_a_workers_report_is_its_done_line(self):
        self.studio.report("agt_work1", "# Verdict\n\nThe sketch works.\n- one\n- two\n- three\n- four")
        status = self.sup.status_of("agt_work1")
        self.assertEqual(status["kind"], "done")
        self.assertEqual(status["text"].split("\n"), ["Verdict", "The sketch works.", "one"])

    def test_the_tools_list_matches_the_role(self):
        for role, expected in (("worker", {"status"}), ("pm", {"workers", "peek", "nudge", "pause", "resume", "stop", "restart"}),
                               ("main", {"workers", "peek"})):
            saved = dict(takama_mcp.ACCESS)
            takama_mcp.ACCESS.update({"role": role})
            try:
                listed = takama_mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
            finally:
                takama_mcp.ACCESS.clear()
                takama_mcp.ACCESS.update(saved)
            self.assertEqual({t["name"] for t in listed} & set(takama_mcp.SUPERVISION_TOOLS), expected, role)
        self.assertEqual(set(takama_mcp.SUPERVISION_TOOLS), set(takama_mcp.SUPERVISION_ROLES))


# -- stuck workers ---------------------------------------------------------------------------------

class StuckWorkers(SupervisionCase):
    def test_a_silent_worker_is_marked_stuck_once_and_its_pm_is_told(self):
        self.studio.update("agt_work1", busy=True)
        self.tick()
        self.tick(workers_mod.LIMITS["first_output"] - 5)
        self.assertIsNone(self.sup.stuck_of("agt_work1"))
        self.tick(10)
        stuck = self.sup.stuck_of("agt_work1")
        self.assertIn("no first sign of life within 10 minutes", stuck["reason"])
        self.assertEqual(self.sup.view("portfolio")[0]["state"], "stuck")
        told = [t for t in self.pair_texts("agt_work1", "agt_pmone") if "looks stuck" in t]
        self.assertEqual(len(told), 1)
        self.assertIn("Follow up with it once yourself", told[0])
        self.tick(60)
        self.assertEqual(len([t for t in self.pair_texts("agt_work1", "agt_pmone") if "looks stuck" in t]), 1, "told once")

    def test_a_restart_keeps_the_clock_instead_of_starting_it_again(self):
        self.studio.update("agt_work1", busy=True)
        self.tick()
        self.tick(workers_mod.LIMITS["first_output"] - 60)
        self.assertIsNone(self.sup.stuck_of("agt_work1"))
        self.sup = workers_mod.Supervisor(self.host, clock=lambda: self.now[0])
        self.host.workers = self.sup
        self.tick(120)
        stuck = self.sup.stuck_of("agt_work1")
        self.assertIsNotNone(stuck, "the 10-minute limit counts from before the restart")
        self.assertIn("no first sign of life within 10 minutes", stuck["reason"])

    def test_a_retired_workers_clock_is_dropped_from_the_store(self):
        self.studio.update("agt_work1", busy=True)
        self.tick()
        self.assertIn("agt_work1", self.studio.store.tables.get("worker_clocks", {}))
        self.studio.update("agt_work1", role="pm")
        self.tick()
        self.assertNotIn("agt_work1", self.studio.store.tables.get("worker_clocks", {}))

    def test_a_sign_of_life_resets_the_clock_and_clears_the_mark(self):
        self.studio.update("agt_work1", busy=True)
        self.tick()
        self.tick(workers_mod.LIMITS["first_output"] + 1)
        self.assertTrue(self.sup.stuck_of("agt_work1"))
        self.call("agt_work1", "status", kind="working", text="back at it")
        self.tick(1)
        self.assertIsNone(self.sup.stuck_of("agt_work1"))
        self.assertIn("Maker A is moving again", [a["text"] for a in self.store.tables["activity"].values()])
        self.tick(workers_mod.LIMITS["report"] - 30)
        self.assertIsNone(self.sup.stuck_of("agt_work1"))
        self.tick(60)
        self.assertIn("no status or report for 20 minutes", self.sup.stuck_of("agt_work1")["reason"])

    def test_a_session_that_never_starts_and_a_held_turn_are_stuck_after_the_start_limit(self):
        self.studio.update("agt_work1", session=None)
        self.studio.update("agt_work2", held_uncertain=True)
        self.tick()
        self.tick(workers_mod.LIMITS["start"] + 1)
        self.assertIn("did not start within 3 minutes", self.sup.stuck_of("agt_work1")["reason"])
        self.assertIn("last turn is uncertain", self.sup.stuck_of("agt_work2")["reason"])

    def test_a_worker_held_or_stopped_on_purpose_is_never_stuck(self):
        self.studio.update("agt_work1", busy=True, paused=studio_mod.HELD_BY_ROBIN)
        self.studio.update("agt_work2", busy=True, stopped=True)
        self.tick()
        self.tick(workers_mod.LIMITS["report"] * 2)
        self.assertEqual((self.sup.stuck_of("agt_work1"), self.sup.stuck_of("agt_work2")), (None, None))

    def test_the_pm_follows_up_once_and_robin_is_asked_only_if_the_worker_is_still_stuck(self):
        self.studio.update("agt_work1", busy=True)
        self.tick()
        self.tick(workers_mod.LIMITS["first_output"] + 1)
        self.assertIsNone(self.sup.stuck_of("agt_work1")["card"])
        self.tick(workers_mod.PM_WAIT - 30)
        self.assertIsNone(self.sup.stuck_of("agt_work1")["card"])
        self.call("agt_pmone", "nudge", worker="Maker A", text="Send me a status line?")
        self.assertTrue(self.sup.stuck_of("agt_work1")["followed_up"])
        self.tick(workers_mod.FOLLOW_UP_WAIT - 5)
        self.assertIsNone(self.sup.stuck_of("agt_work1")["card"], "Robin is not asked while the follow-up has time")
        self.tick(10)
        card = self.studio.store.tables["thread_entries"][self.sup.stuck_of("agt_work1")["card"]]
        self.assertEqual((card["kind"], card["options"], card["from"], card["to"]),
                         ("decision", workers_mod.CARD_OPTIONS, studio_mod.HOST_SENDER, [studio_mod.ROBIN]))
        self.assertIn("its PM followed up once", self.studio.book.texts(card["thread"])[card["id"]])
        self.tick(600)
        self.assertEqual(len([e for e in self.studio.store.tables["thread_entries"].values() if e.get("worker_card")]), 1)

    def test_a_pm_that_never_follows_up_does_not_keep_robin_in_the_dark(self):
        self.studio.update("agt_work1", busy=True)
        self.tick()
        self.tick(workers_mod.LIMITS["first_output"] + 1)
        self.tick(workers_mod.PM_WAIT + 1)
        card = self.studio.store.tables["thread_entries"][self.sup.stuck_of("agt_work1")["card"]]
        self.assertIn("its PM did not follow up in time", self.studio.book.texts(card["thread"])[card["id"]])

    def test_robins_answer_on_the_card_stops_or_restarts_the_worker_and_a_forged_card_does_nothing(self):
        self.studio.update("agt_work1", busy=True)
        self.tick()
        self.tick(workers_mod.LIMITS["first_output"] + 1)
        self.tick(workers_mod.PM_WAIT + 1)
        card = self.studio.store.tables["thread_entries"][self.sup.stuck_of("agt_work1")["card"]]
        forged = {**card, "id": "evt_forged", "from": "agt_work2"}
        self.sup.decided(forged, workers_mod.STOP_IT)
        self.assertFalse(self.studio.agent("agt_work1").get("stopped"))
        self.studio.robin_decide(card["id"], workers_mod.CARD_OPTIONS.index(workers_mod.STOP_IT))
        agent = self.studio.agent("agt_work1")
        self.assertEqual((agent.get("stopped"), agent.get("rest")), (True, "robin"))
        self.assertIsNone(self.sup.stuck_of("agt_work1"))


class StuckWithoutAPm(Clocked):
    def test_a_worker_with_no_pm_asks_robin_at_once(self):
        self.studio.register("agt_alone1", name="Alone", role="worker", world="portfolio", provider="codex", session="s",
                             parent=None, cwd=str(self.vault))
        self.studio.update("agt_alone1", busy=True)
        self.tick()
        self.tick(workers_mod.LIMITS["first_output"] + 1)
        self.assertIn("no first sign of life", self.sup.stuck_of("agt_alone1")["reason"])
        self.assertTrue(self.sup.stuck_of("agt_alone1")["card"])


# -- a PM's tools ----------------------------------------------------------------------------------

class PmTools(SupervisionCase):
    def test_workers_lists_only_the_pms_own_project_with_state_status_age_and_cost(self):
        self.call("agt_work1", "status", kind="working", text="sketching")
        self.now[0] += 30
        rows = self.call("agt_pmone", "workers")["workers"]
        self.assertEqual([r["name"] for r in rows], ["Maker A", "Maker B"])
        first = rows[0]
        self.assertEqual((first["state"], first["status"]["kind"], first["status"]["age_s"], first["provider"]),
                         ("idle", "working", 30, "codex"))
        self.assertEqual(set(first["cost"]), {"tokens", "cached", "note"})
        self.assertEqual(self.call("agt_pmtwo", "workers")["workers"][0]["name"], "Other Maker")
        self.refused("agt_work1", "workers", "for a PM or Main")

    def test_peek_shows_the_newest_report_even_when_an_older_one_sits_in_a_longer_thread(self):
        busy, quiet = (self.studio.book.open("portfolio", self.vault / "Projects" / "Portfolio", title, ["agt_work1", "agt_pmone"])["id"]
                       for title in ("Busy", "Quiet"))
        for _ in range(4):
            self.studio.book.post(busy, "agt_pmone", "More, please")
        self.studio.book.post(busy, "agt_work1", "The older report", kind="report")
        self.studio.book.post(quiet, "agt_work1", "The newer report", kind="report")
        self.assertIn("newer", self.call("agt_pmone", "peek", worker="agt_work1")["report"])

    def test_peek_is_capped_and_read_only(self):
        self.studio.report("agt_work1", "Verdict " + "word " * 900)
        self.call("agt_work1", "status", kind="working", text="polishing")
        for n in range(12):
            self.studio.note("Maker A did step " + str(n) + " " + "y" * 100, agent="agt_work1", world="portfolio")
        out = self.call("agt_pmone", "peek", worker="agt_work1")
        self.assertLessEqual(len(repr(out)), workers_mod.PEEK_MAX)
        self.assertEqual((out["worker"], out["status"]["kind"]), ("Maker A", "working"))
        self.assertTrue(out["report"].startswith("Verdict word"))
        self.assertLessEqual(len(out["activity"]), 6)

    def test_nudge_sends_one_short_message_to_the_worker(self):
        result = self.call("agt_pmone", "nudge", worker="Maker B", text="Status please")
        self.assertEqual(result["to"], "Maker B")
        self.assertIn("Status please", self.pair_texts("agt_pmone", "agt_work2"))
        self.refused("agt_pmone", "nudge", "short message", worker="Maker B", text="  ")

    def test_pause_and_resume_use_the_hold(self):
        self.call("agt_pmone", "pause", worker="Maker A")
        self.assertEqual(self.studio.agent("agt_work1")["paused"], studio_mod.HELD_BY_PM)
        self.assertEqual(self.sup.state_of(self.studio.agent("agt_work1")), "paused")
        self.call("agt_pmone", "resume", worker="Maker A")
        self.assertIsNone(self.studio.agent("agt_work1")["paused"])

    def test_a_pm_cannot_release_what_robin_holds_or_an_uncertain_turn(self):
        self.studio.robin_hold("agt_work1")
        self.refused("agt_pmone", "resume", "only Robin can release it", worker="Maker A")
        self.refused("agt_pmone", "pause", "Robin holds", worker="Maker A")
        self.studio.update("agt_work2", held_uncertain=True)
        self.refused("agt_pmone", "resume", "is not paused by you", worker="Maker B")
        self.assertTrue(self.studio.agent("agt_work2")["held_uncertain"])

    def test_stop_ends_the_worker_and_it_stays_stopped_until_restarted(self):
        result = self.call("agt_pmone", "stop", worker="Maker A", reason="off brief")
        self.assertEqual(result, {"stopped": "agt_work1"})
        agent = self.studio.agent("agt_work1")
        self.assertEqual((agent["stopped"], agent["rest"]), (True, "pm"))
        self.assertIn("Portfolio PM stopped Maker A (off brief)", [a["text"] for a in self.store.tables["activity"].values()])
        ok, why = self.host.charter.may_wake(self.studio, agent)
        self.assertFalse(ok)
        self.assertIn("its PM stopped it", why)

    def test_restart_wakes_a_fresh_session_with_the_same_task_and_counts_as_a_start(self):
        request = self.host.launches.propose("agt_pmone", {"role": "worker", "name": "Maker Z", "provider": "codex",
                                                           "task": "Make three stills of the serve."})
        record = self.store.tables["launches"][request["request"]]
        if record["status"] == "proposed":
            self.host.robin_studio("launch", {"request": record["id"], "revision": record["revision"], "decision": "approve"})
        self.assertTrue(self.settle(lambda: self.store.tables["launches"][request["request"]].get("agent")))
        agent_id = self.store.tables["launches"][request["request"]]["agent"]
        self.assertTrue(self.settle(lambda: self.studio.agents().get(agent_id, {}).get("session")))
        self.studio.update(agent_id, failed="boom")
        before = len(self.host.charter.recent)
        self.codex.specs.clear()
        self.assertEqual(self.call("agt_pmone", "restart", worker="Maker Z"), {"restarted": agent_id})
        self.assertTrue(self.settle(lambda: self.codex.specs))
        self.assertEqual(len(self.host.charter.recent), before + 1, "an automatic start")
        self.assertIn("Make three stills of the serve.", self.codex.specs[-1].prompt)
        self.assertTrue(self.settle(lambda: not self.studio.agent(agent_id).get("failed")
                                    and self.studio.agent(agent_id).get("session")))
        self.assertTrue(self.studio.agent(agent_id)["grant"], "its grant is kept")

    def test_restart_is_refused_when_the_charter_would_refuse_the_start(self):
        self.host.charter.starts_per_hour = 0
        self.studio.update("agt_work1", failed="boom")
        self.refused("agt_pmone", "restart", "could not restart", worker="Maker A")

    def test_a_pm_reaches_only_its_own_projects_workers(self):
        for name, args in (("peek", {"worker": "Other Maker"}), ("nudge", {"worker": "agt_othr1", "text": "hi"}),
                           ("pause", {"worker": "agt_othr1"}), ("resume", {"worker": "agt_othr1"}),
                           ("stop", {"worker": "agt_othr1"}), ("restart", {"worker": "agt_othr1"})):
            self.refused("agt_pmone", name, "no worker called", **args)
        self.assertFalse(self.studio.agent("agt_othr1").get("stopped"))
        self.refused("agt_pmone", "stop", "no worker called", worker="agt_pmtwo")
        self.refused("agt_pmone", "peek", "no worker called", worker="Portfolio PM")

    def test_main_sees_every_project_but_cannot_stop_or_restart(self):
        listing = self.call("agt_main", "workers")["projects"]
        self.assertEqual({p["project"] for p in listing}, {"portfolio", "other"})
        self.assertEqual([w["name"] for w in self.call("agt_main", "workers", project="Other")["workers"]], ["Other Maker"])
        self.assertEqual(self.call("agt_main", "peek", worker="Other Maker")["worker"], "Other Maker")
        for name in ("nudge", "pause", "resume", "stop", "restart"):
            self.refused("agt_main", name, "the PM's or Robin's call", worker="agt_othr1", text="hi")
        self.assertFalse(self.studio.agent("agt_othr1").get("stopped"))

    def test_a_worker_cannot_use_a_supervision_tool(self):
        for name in ("workers", "peek", "nudge", "pause", "resume", "stop", "restart"):
            self.refused("agt_work1", name, "", worker="agt_work2", text="x")
        self.assertFalse(self.studio.agent("agt_work2").get("stopped"))


# -- the owner's actions ---------------------------------------------------------------------------

class OwnerActions(_HostCase):
    def setUp(self):
        super().setUp()
        self._make_project("Portfolio")
        self.studio.add_world("portfolio", self.vault.resolve() / "Projects" / "Portfolio", name="Portfolio")
        for agent_id, name, role, parent in (("agt_pmone", "Portfolio PM", "pm", None), ("agt_work1", "Maker A", "worker", "agt_pmone"),
                                             ("agt_work2", "Maker B", "worker", "agt_pmone")):
            self.studio.register(agent_id, name=name, role=role, world="portfolio", provider="codex", session="s-" + agent_id,
                                 parent=parent, cwd=str(self.vault))
        self.studio.update("agt_work1", busy=True, grant=["Projects/Portfolio/Exploration/Maker A"])

    def act(self, name, body):
        return self._post("/api/owner/" + name, body)

    def test_each_owner_action_works_on_a_worker(self):
        self.studio.report("agt_work1", "All done here.")
        status, body = self.act("worker_peek", {"agent": "agt_work1"})
        self.assertEqual((status, body["result"]["worker"], body["result"]["status"]["kind"]), (200, "Maker A", "done"))
        self.assertEqual(self.act("worker_pause", {"agent": "agt_work1"})[1]["result"], {"paused": "agt_work1"})
        self.assertEqual(self.studio.agent("agt_work1")["paused"], studio_mod.HELD_BY_ROBIN)
        self.assertEqual(self.act("worker_resume", {"agent": "agt_work1"})[1]["result"], {"resumed": "agt_work1"})
        self.assertIsNone(self.studio.agent("agt_work1")["paused"])
        status, body = self.act("worker_stop", {"agent": "agt_work1", "reason": "enough"})
        self.assertEqual((status, body["result"]), (200, {"stopped": "agt_work1"}))
        self.assertEqual(self.studio.agent("agt_work1")["rest"], "robin")
        status, body = self.act("worker_restart", {"agent": "agt_work1"})
        self.assertEqual((status, body["result"]), (200, {"restarted": "agt_work1"}))

    def test_these_actions_reach_workers_only(self):
        status, body = self.act("worker_stop", {"agent": "agt_pmone"})
        self.assertEqual(status, 400)
        self.assertIn("not a worker", body["error"])
        self.assertEqual(self.act("worker_peek", {"agent": "agt_nobody"})[0], 400)

    def test_a_seat_token_is_refused_every_one_of_them(self):
        token = self.tokens.issue("agt_pmone")
        for name in workers_mod.OWNER_ACTIONS:
            request = urllib.request.Request(
                self.url + "/api/owner/" + name, data=json.dumps({"agent": "agt_work1"}).encode(), method="POST",
                headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(request, timeout=10)
            self.assertEqual(caught.exception.code, 401, name)
        self.assertFalse(self.studio.agent("agt_work1").get("stopped"))
        self.assertIsNone(self.studio.agent("agt_work1").get("paused"))

    def test_the_project_view_lists_each_worker_with_state_status_and_cost(self):
        self.host.workers.record_status("agt_work1", "working", "second pass")
        status, body = self._get("/api/owner/project?world=portfolio")
        self.assertEqual(status, 200)
        rows = {w["name"]: w for w in body["workers"]}
        self.assertEqual(set(rows), {"Maker A", "Maker B"})
        self.assertEqual((rows["Maker A"]["state"], rows["Maker A"]["status"]["text"], rows["Maker B"]["status"]),
                         ("working", "second pass", None))
        self.assertEqual(set(rows["Maker A"]["status"]), {"kind", "text", "at", "age_s"})
        self.assertEqual(set(rows["Maker A"]["cost"]), {"tokens", "cached", "note"})


if __name__ == "__main__":
    unittest.main()
