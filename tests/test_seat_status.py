"""How many agents run, the context gauge, and the handoff before a rest."""
import os
import time
from unittest import mock

from agents import context_fill
from agents import resident_home
from server import owner_api
from studio import studio as studio_mod
from host_case import HostCase


class SeatStatus(HostCase):
    def started(self):
        return self.started_pm()

    def handoff_file(self, pm):
        file = self.vault / self.studio.agent(pm)["handoff"]
        file.parent.mkdir(parents=True, exist_ok=True)
        return file

    # -- how many run ------------------------------------------------------------------------------

    def test_state_counts_working_and_alive_agents_per_project_and_the_hourly_starts(self):
        pm = self.started()
        self.studio.update(pm, busy=True)
        live = owner_api.state(self.studio, charter=self.host.charter)["live"]
        self.assertEqual((live["working"], live["alive"], live["cap"]), (1, 2, self.host.charter.live_agents))
        self.assertEqual(live["per_world"]["portfolio"], {"working": 1, "alive": 1, "cap": self.host.charter.live_per_project})
        self.assertEqual(live["starts_cap"], self.host.charter.starts_per_hour)
        self.assertIsNone(live["next_start_at"])
        self.studio.update(pm, stopped=True, busy=False)
        live = owner_api.state(self.studio, charter=self.host.charter)["live"]
        self.assertEqual((live["working"], live["alive"]), (0, 1))
        self.assertNotIn("live", owner_api.state(self.studio))

    def test_idle_sessions_an_earlier_run_left_awake_are_stopped_and_others_go_on(self):
        pm = self.started()
        self.studio.update(pm, provider="claude", cwd="/work/pm", session="aaaaaaaa")
        stopped = []

        class Claude:
            def idle_sessions(self):
                return [("aaaaaaaa", "/work/pm"), ("bbbbbbbb", "/work/pm"), ("cccccccc", "/somewhere/else"), ("dddddddd", "")]

            def stop(self, session):
                stopped.append(session)

        self.host.adapters = {"claude": Claude()}
        self.studio.deliverer.attach = mock.Mock(attached=lambda provider, session: session == "bbbbbbbb")
        name = self.studio.agent(pm)["name"]
        self.assertEqual(self.host.stop_leftovers(), [name])
        self.assertEqual(stopped, ["aaaaaaaa"], "not the one Robin has open, nor one from another folder")
        self.assertFalse(self.studio.agent(pm).get("stopped"), "it sleeps: the next message wakes it")
        Claude.stop = mock.Mock(side_effect=OSError("no answer"))
        self.assertEqual(self.host.stop_leftovers(), [])

    def test_a_saved_session_with_no_process_is_asleep_and_is_not_counted_awake(self):
        pm = self.started()
        studio, main = self.studio, next(a["id"] for a in self.studio.agents().values() if a["role"] == "main")
        studio.update(pm, provider="claude", busy=False)
        session, live = studio.agent(pm)["session"], set()

        class Claude:
            def live_sessions(self):
                if live is None:
                    raise OSError("no answer")
                return live

        class TurnOnly:
            needs_live_process = False

        self.host.adapters = {"claude": Claude(), studio.agent(main)["provider"]: TurnOnly()}

        def look():
            self.host.refresh_live()
            state = self.host.robin_state()
            seats = {a["id"]: a for a in state["agents"]}
            return seats[pm], seats[main], state["live"]

        seat, main_seat, counts = look()
        self.assertEqual((seat["state"], seat["asleep"], main_seat["asleep"]), ("idle", True, True))
        self.assertEqual((counts["awake"], counts["alive"]), (0, 2), "the caps still count a seat that can wake")
        self.assertEqual(counts["per_world"]["portfolio"]["awake"], 0)
        studio.update(main, busy=True)
        self.assertEqual(look()[2]["awake"], 1)
        live.add(session)
        seat, _, counts = look()
        self.assertEqual((seat["asleep"], counts["awake"], counts["per_world"]["portfolio"]["awake"]), (False, 2, 1))
        live = None
        self.assertFalse(look()[0]["asleep"])

    def test_next_start_time_appears_only_when_the_hourly_cap_is_used(self):
        self.host.charter.starts_per_hour = 2
        now = time.time()
        self.host.charter.recent = [now - 600, now - 60]
        live = self.host.charter.usage(self.studio)
        self.assertEqual(live["starts_this_hour"], 2)
        self.assertIsNotNone(live["next_start_at"])
        self.host.charter.recent = [now - 60]
        self.assertIsNone(self.host.charter.usage(self.studio)["next_start_at"])

    def test_host_state_carries_live(self):
        self.assertIn("live", self.host.robin_state())

    # -- the context gauge -------------------------------------------------------------------------

    def test_context_is_stored_with_when_it_was_measured_and_marked_an_estimate_for_claude(self):
        pm = self.started()
        self.host.check_context(pm, measure=lambda a: (50_000, 200_000), now=1000.0)
        self.assertEqual(self.studio.agent(pm)["context"], {"tokens": 50_000, "window": 200_000, "measured_at": 1000.0})
        view = next(a for a in owner_api.state(self.studio)["agents"] if a["id"] == pm)
        self.assertFalse(view["context"]["estimate"])
        self.studio.update(pm, provider="claude")
        view = next(a for a in owner_api.state(self.studio)["agents"] if a["id"] == pm)
        self.assertTrue(view["context"]["estimate"])

    def test_an_unmeasured_turn_marks_the_old_measure_stale_and_a_brand_with_none_is_skipped(self):
        pm = self.started()
        self.host.check_context(pm, measure=lambda a: None)
        self.assertIsNone(self.studio.agent(pm).get("context"))
        self.host.check_context(pm, measure=lambda a: (50_000, 200_000))
        self.host.check_context(pm, measure=lambda a: None)
        self.assertTrue(self.studio.agent(pm)["context"]["stale"])
        self.host.check_context(pm, measure=lambda a: (60_000, 200_000))
        self.assertNotIn("stale", self.studio.agent(pm)["context"])

    # -- the handoff -------------------------------------------------------------------------------

    def host_lines(self, pm):
        return [e for e in self.studio.book.entries(self.studio.ensure_project_room("portfolio"))
                if e["from"] == studio_mod.HOST_SENDER]

    def test_at_the_lower_threshold_the_seat_is_asked_once_and_not_rested(self):
        pm = self.started()
        self.handoff_file(pm)
        measure = lambda a: (125_000, 200_000)  # 62%
        self.host.check_context(pm, measure=measure)
        ask = self.studio.agent(pm)["handoff_ask"]
        self.assertTrue(ask["sent"])
        self.assertEqual(len(self.host_lines(pm)), 1)
        self.assertTrue(any("asked" in t and "handoff" in t for t in self.activity()))
        self.host.check_context(pm, measure=measure)
        self.assertEqual(len(self.host_lines(pm)), 1)
        self.assertFalse(self.studio.agent(pm).get("stopped"))
        self.host.check_context(pm, measure=lambda a: (10_000, 200_000))
        self.assertIsNone(self.studio.agent(pm).get("handoff_ask"))

    def test_hotarus_memory_keeps_the_form_he_gave_it(self):
        pm = self.started()
        self.handoff_file(pm).write_text("I keep thinking about gaps.\n" * 400)
        with mock.patch.object(resident_home, "AGENT", pm):
            self.host.check_context(pm, measure=lambda a: (10_000, 200_000))
            self.assertEqual(self.host_lines(pm), [], "nothing is asked for its length or its shape")
            self.host.check_context(pm, measure=lambda a: (125_000, 200_000))
        asked = str(self.host_lines(pm))
        self.assertIn("in whatever form suits you", asked)
        for word in ("## Goal", "Evidence", "Decisions", "8,000"):
            self.assertNotIn(word, asked)
        self.assertNotIn("## Goal", resident_home.prompt(folder="f", sight="s", rules="r", handoff="h", task=resident_home.AGAIN, room="evt"))
        self.assertTrue((self.handoff_file(pm).parent / "handoff-archive.md").is_file())

    def test_past_the_rest_threshold_it_waits_for_the_handoff_then_rests(self):
        pm = self.started()
        file = self.handoff_file(pm)
        self.host.check_context(pm, measure=lambda a: (125_000, 200_000))
        self.host.check_context(pm, measure=lambda a: (140_000, 200_000))
        self.assertFalse(self.studio.agent(pm).get("stopped"), "the handoff has not changed since the request")
        file.write_text("everything the next session needs")
        os.utime(file, (time.time() + 5, time.time() + 5))
        self.host.check_handoff_waits()
        seat = self.studio.agent(pm)
        self.assertTrue(seat.get("stopped"))
        self.assertEqual(seat["rest"], "rollover")
        self.assertIsNone(seat.get("handoff_ask"))
        self.assertFalse(any("may be missing" in t for t in self.activity()))

    def test_after_the_time_limit_it_rests_anyway_and_says_the_handoff_may_lag(self):
        pm = self.started()
        file = self.handoff_file(pm)
        file.write_text("old")
        os.utime(file, (time.time() - 2400, time.time() - 2400))
        self.host.check_context(pm, measure=lambda a: (125_000, 200_000), now=time.time() - 400)
        self.host.check_context(pm, measure=lambda a: (140_000, 200_000), now=time.time() - 400)
        self.assertFalse(self.studio.agent(pm).get("stopped"), "idle for under the limit")
        self.host.check_handoff_waits(now=time.time() - 400 + context_fill.HANDOFF_WAIT - 1)
        self.assertFalse(self.studio.agent(pm).get("stopped"))
        self.host.check_handoff_waits()
        self.assertTrue(self.studio.agent(pm).get("stopped"))
        line = next(t for t in self.activity() if "may be missing" in t)
        self.assertIn("was rested with a handoff last written 40 min ago; it may be missing recent work.", line)

    def test_a_busy_seat_is_not_rested_by_the_time_limit(self):
        pm = self.started()
        self.handoff_file(pm)
        self.host.check_context(pm, measure=lambda a: (125_000, 200_000), now=1.0)
        self.host.check_context(pm, measure=lambda a: (140_000, 200_000), now=1.0)
        self.studio.update(pm, busy=True)
        self.host.check_handoff_waits()
        self.assertFalse(self.studio.agent(pm).get("stopped"))

    def test_robin_can_ask_for_a_handoff_now_and_a_resting_seat_cannot_be_asked(self):
        pm = self.started()
        self.handoff_file(pm)
        self.host.robin_studio("handoff_ask", {"agent": pm})
        self.assertEqual(self.studio.agent(pm)["handoff_ask"]["by"], "robin")
        self.assertEqual(len(self.host_lines(pm)), 1)
        self.assertTrue(any(t.startswith("Robin asked") for t in self.activity()))
        self.studio.update(pm, stopped=True)
        with self.assertRaises(Exception):
            self.host.robin_studio("handoff_ask", {"agent": pm})

    # -- compact -----------------------------------------------------------------------------------

    def compacting(self, pm):
        return next(a for a in owner_api.state(self.studio)["agents"] if a["id"] == pm)["compacting"]

    def test_compact_asks_for_the_handoff_then_rests_the_seat_however_full_it_is(self):
        pm = self.started()
        file = self.handoff_file(pm)
        file.write_text("old")
        os.utime(file, (time.time() - 60, time.time() - 60))
        self.assertFalse(self.compacting(pm))
        self.host.robin_studio("handoff_ask", {"agent": pm, "compact": True})
        self.assertTrue(self.compacting(pm))
        self.assertTrue(self.host_lines(pm)[-1]["id"])
        with self.assertRaises(studio_mod.Conflict):
            self.host.robin_studio("handoff_ask", {"agent": pm, "compact": True})
        measure = lambda a: (10_000, 200_000)
        self.host.check_context(pm, measure=measure)
        self.assertFalse(self.studio.agent(pm).get("stopped"), "its handoff is still the old one")
        self.assertTrue(self.compacting(pm), "a nearly empty conversation is compacted all the same")
        file.write_text("what the next session needs")
        os.utime(file, (time.time() + 5, time.time() + 5))
        with self.studio._agent_lock(pm):
            self.assertFalse(self.host.finish_compact(pm), "a message on its way comes first, and the host does not wait")
        self.host.check_context(pm, measure=measure)
        seat = self.studio.agent(pm)
        self.assertEqual((seat.get("stopped"), seat["rest"], seat.get("handoff_ask")), (True, "rollover", None))
        self.assertFalse(self.compacting(pm))
        self.assertTrue(any("was compacted" in t for t in self.activity()))

    def test_a_seat_that_writes_no_handoff_is_not_compacted_and_keeps_its_conversation(self):
        pm = self.started()
        file = self.handoff_file(pm)
        file.write_text("old")
        os.utime(file, (time.time() - 60, time.time() - 60))
        self.host.robin_studio("handoff_ask", {"agent": pm, "compact": True})
        later = time.time() + context_fill.HANDOFF_WAIT + 1
        self.studio.turns[pm] = "now"
        self.host.check_handoff_waits(now=later)
        self.assertTrue(self.compacting(pm), "it is still at work on it")
        self.studio.turns.pop(pm)
        self.host.check_handoff_waits(now=later)
        self.assertFalse(self.compacting(pm))
        self.assertFalse(self.studio.agent(pm).get("stopped"))
        self.assertTrue(any("was not compacted" in t for t in self.activity()))

    def test_a_working_or_paused_seat_is_not_asked_to_compact(self):
        pm = self.started()
        self.handoff_file(pm)
        for change in ({"busy": True}, {"busy": False, "paused": "robin"}):
            self.studio.update(pm, **change)
            with self.assertRaises(studio_mod.Conflict):
                self.host.robin_studio("handoff_ask", {"agent": pm, "compact": True})
        self.assertEqual(self.host_lines(pm), [])

    def test_handoff_view_says_when_it_was_written_and_whether_it_is_behind(self):
        pm = self.started()
        file = self.handoff_file(pm)
        view = lambda: next(a for a in owner_api.state(self.studio)["agents"] if a["id"] == pm)["handoff"]
        self.assertEqual(view()["path"], "Projects/Portfolio/TAKAMA/handoff.md")
        self.assertIsNone(view()["written_at"])
        file.write_text("x")
        os.utime(file, (time.time() - 3600, time.time() - 3600))
        self.assertFalse(view()["behind"])
        room = self.studio.ensure_project_room("portfolio")
        for n in range(owner_api.HANDOFF_BEHIND_POSTS):
            self.studio.book.join(room, pm)
            self.studio.book.post(room, pm, "update " + str(n), to=None)
        self.assertTrue(view()["behind"])
        file.write_text("fresh")
        self.assertFalse(view()["behind"])
