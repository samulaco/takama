"""Host signals (stall, loop, budget, drift, deadline) become cards for the owner, never messages to a PM. Offline."""
import unittest

from studio import ledger as ledger_mod
from server import owner_api
from studio import signals as signals_mod
from studio import studio as studio_mod
from test_ledger import LedgerCase


class Signals(LedgerCase):
    def setUp(self):
        super().setUp()
        self.tool("agt_pmone", action="add", text="Three hero stills")
        self.tool("agt_pmone", action="add", text="A title card")
        self.keeper.set_run("portfolio", 8, by="Robin")
        self.room = self.studio.ensure_project_room("portfolio")
        self.store.commit({"agent_turns": {"agt_pmone": []}})
        self.signals = self.host.signals

    def tick(self):
        return self.signals.tick(force=True)

    def cards(self, kind=None):
        return [e for e in self.studio.book.entries(self.studio.desk_thread())
                if e["from"] == studio_mod.HOST_SENDER and e["kind"] == "decision"
                and (kind is None or e["signal"]["kind"] == kind)]

    def answer(self, card, option):
        self.studio.robin_decide(card["id"], card["options"].index(option))

    def settled(self, card):
        return [self.studio.book.texts(r["thread"])[r["id"]] for r in self.studio.book.replies_to(card["id"])]

    # -- stall -------------------------------------------------------------------------------------

    def test_a_quiet_ledger_under_a_run_is_a_stall_card_for_robin_not_a_message_to_the_pm(self):
        self.assertEqual(self.tick(), [])
        self.now[0] += signals_mod.STALL_MINUTES * 60 + 1
        self.assertEqual(self.tick(), ["portfolio:stall"])
        (card,) = self.cards("stall")
        self.assertEqual(card["to"], [studio_mod.ROBIN])
        self.assertEqual(card["options"], signals_mod.OPTIONS["stall"])
        self.assertIn("Portfolio has stalled", self.studio.book.texts(card["thread"])[card["id"]])
        self.assertFalse([e for e in self.studio.book.entries(self.room) if e["kind"] == "decision"],
                         "nothing in the PM's room")
        self.assertEqual(self.tick(), [], "raised once per episode")
        needs = owner_api._needs(self.studio, {a["id"]: {**a, "state": "idle"} for a in self.studio.agents().values()})
        self.assertIn(card["id"], [n["entry"] for n in needs])

    def test_a_stall_settles_itself_when_the_ledger_moves(self):
        self.now[0] += signals_mod.STALL_MINUTES * 60 + 1
        self.tick()
        (card,) = self.cards("stall")
        self.tool("agt_pmone", action="update", item="L1", status="doing")
        self.tick()
        self.assertEqual(self.settled(card), ["Settled: the ledger moved again."])
        self.now[0] += signals_mod.STALL_MINUTES * 60 + 1
        self.assertEqual(self.tick(), ["portfolio:stall"], "a new stall is a new card")

    def test_continue_it_now_continues_the_pm_inside_the_quiet_wait(self):
        self.now[0] += signals_mod.STALL_MINUTES * 60 + 1
        self.tick()
        self.store.commit({"agent_turns": {"agt_pmone": [self.now[0] - 60]}})
        self.answer(self.cards("stall")[0], signals_mod.CONTINUE_NOW)
        lines = [e for e in self.host_lines(self.room) if e["text"].startswith("Continue from the ledger")]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["to"], ["agt_pmone"])

    def test_no_stall_card_for_a_pm_already_held_or_in_a_cooldown(self):
        self.now[0] += signals_mod.STALL_MINUTES * 60 + 1
        for changes in ({"paused": "loop limit"}, {"cooldown": {"until": self.now[0] + 600}}):
            self.studio.update("agt_pmone", **changes)
            self.assertEqual(self.tick(), [])
            self.studio.update("agt_pmone", paused=None, cooldown=None)

    # -- loop --------------------------------------------------------------------------------------

    def test_an_item_sent_back_three_times_is_a_loop_and_robin_can_drop_it(self):
        for _ in range(signals_mod.LOOP_REOPENS):
            self.tool("agt_pmone", action="update", item="L1", status="ready", evidence="Projects/Portfolio/a.png")
            self.tool("agt_pmone", action="update", item="L1", status="open")
        self.assertIn("portfolio:loop", self.tick())
        (card,) = self.cards("loop")
        self.assertIn("L1", self.studio.book.texts(card["thread"])[card["id"]])
        self.answer(card, signals_mod.DROP_ITEM)
        self.assertEqual(self.keeper._book("portfolio")["items"]["L1"]["status"], "dropped")

    # -- budget ------------------------------------------------------------------------------------

    def test_todays_continues_used_up_is_a_budget_card_and_robin_can_allow_more(self):
        self.keeper.nudges_per_day = 1
        self.keeper.tick(force=True)
        self.assertEqual(self.keeper.why_not("portfolio"), "it was continued recently")
        self.assertIn("portfolio:budget", self.tick())
        self.answer(self.cards("budget")[0], signals_mod.ALLOW_MORE)
        self.now[0] += ledger_mod.NUDGE_MINUTES * 60 + 1
        self.assertIsNone(self.keeper.why_not("portfolio"))
        self.keeper.tick(force=True)
        self.assertIn("portfolio:budget", self.tick(), "used up again after the extra ones: a new card")

    # -- drift -------------------------------------------------------------------------------------

    def test_a_ledger_that_grows_past_half_since_the_run_began_is_drift(self):
        for n in range(signals_mod.DRIFT_MIN - 1):
            self.tool("agt_pmone", action="add", text="Extra piece " + str(n))
        self.assertNotIn("portfolio:drift", self.tick())
        self.tool("agt_pmone", action="add", text="One more extra piece")
        self.assertIn("portfolio:drift", self.tick())
        card = self.cards("drift")[0]
        self.assertIn("grew from 2 to 7", self.studio.book.texts(card["thread"])[card["id"]])
        self.answer(card, signals_mod.STOP_RUN)
        self.assertFalse(self.keeper.running("portfolio"))

    # -- deadline ----------------------------------------------------------------------------------

    def test_a_run_that_ends_with_work_open_asks_to_run_again_and_settles_the_rest(self):
        self.now[0] += signals_mod.STALL_MINUTES * 60 + 1
        self.tick()
        (stall,) = self.cards("stall")
        self.now[0] += 8 * 3600
        self.assertIn("portfolio:deadline", self.tick())
        self.assertEqual(self.settled(stall), ["Settled: the run ended."])
        self.answer(self.cards("deadline")[0], signals_mod.RUN_AGAIN)
        self.assertTrue(self.keeper.running("portfolio"))

    def test_a_card_not_raised_by_the_host_does_nothing(self):
        self.now[0] += signals_mod.STALL_MINUTES * 60 + 1
        self.tick()
        (card,) = self.cards("stall")
        forged = {**card, "id": "evt_forged", "from": "agt_pmone"}
        self.host._decided(forged, signals_mod.STOP_RUN)
        self.assertTrue(self.keeper.running("portfolio"))
        self.host._decided({**card, "id": "evt_old"}, signals_mod.STOP_RUN)
        self.assertTrue(self.keeper.running("portfolio"), "only the current card counts")


if __name__ == "__main__":
    unittest.main()
