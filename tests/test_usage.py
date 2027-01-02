"""Plan usage from each brand's own answer and each Claude seat's status line, one key per session, and when a continue is skipped. Offline."""
import json
import threading
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from agents import providers
from studio import signals as signals_mod
from studio import studio as studio_mod
import usage as usage_mod
from test_ledger import LedgerCase


def status_json(five=None, week=None, *, resets=2_000_010_000):
    limits = {}
    if five is not None:
        limits["five_hour"] = {"used_percentage": five, "resets_at": resets}
    if week is not None:
        limits["seven_day"] = {"used_percentage": week, "resets_at": resets + 86_400}
    return json.dumps({"session_id": "s", "rate_limits": limits})


class Reading(unittest.TestCase):
    def test_the_status_line_writes_the_windows_and_nothing_else(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "usage.json"
            reading = usage_mod.record(status_json(23.5, 41.2), path, now=5.0)
            self.assertEqual(json.loads(path.read_text()), reading)
            self.assertEqual(reading["five_hour"], {"used": 23.5, "resets_at": 2_000_010_000})
            self.assertEqual(reading["at"], 5.0)
            self.assertEqual(sorted(reading), ["at", "five_hour", "seven_day"])
            for raw in ("not json", json.dumps({"model": {}}), json.dumps({"rate_limits": {}}), "[]"):
                self.assertIsNone(usage_mod.record(raw, Path(tmp) / "other.json"))
            self.assertFalse((Path(tmp) / "other.json").exists())


def answer(five=17, week=39, resets=2_000_010_000):
    windows = {"primary": {"usedPercent": five, "windowDurationMins": 300, "resetsAt": resets},
               "secondary": {"usedPercent": week, "windowDurationMins": 10080, "resetsAt": resets + 86_400}}
    return {"rateLimits": {"limitId": "other", "primary": None}, "rateLimitsByLimitId": {"codex": windows}}


class CodexSays(unittest.TestCase):
    def test_its_windows_are_told_apart_by_length(self):
        self.assertEqual(usage_mod.codex_reading(answer(), 5.0), {
            "at": 5.0, "five_hour": {"used": 17.0, "resets_at": 2_000_010_000}, "seven_day": {"used": 39.0, "resets_at": 2_000_096_400}})
        weekly = {"rateLimits": {"primary": {"usedPercent": 3, "windowDurationMins": 10080}, "secondary": None}}
        self.assertEqual(usage_mod.codex_reading(weekly, 5.0), {"at": 5.0, "seven_day": {"used": 3.0, "resets_at": None}})
        for nothing in (None, {}, {"rateLimits": None}, {"rateLimits": {"primary": {"usedPercent": 3, "windowDurationMins": 60}}}):
            self.assertIsNone(usage_mod.codex_reading(nothing, 5.0))

    def program(self, body):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "codex"
        path.write_text("#!/usr/bin/env python3\nimport json, sys, time\n" + body)
        os.chmod(path, 0o755)
        return str(path)

    def test_it_is_asked_once_and_starts_no_conversation(self):
        log = Path(self.program("")).with_name("log")
        path = self.program("""
for line in sys.stdin:
    m = json.loads(line)
    open(%r, "a").write(m["method"] + " ")
    if m.get("id") == 1: print(json.dumps({"method": "other/news"})); print(json.dumps({"id": 1, "result": {}}), flush=True)
    if m.get("id") == 2: print(json.dumps({"id": 2, "result": {"said": True}}), flush=True)
""" % str(log))
        self.assertEqual(usage_mod.codex_limits(path), {"said": True})
        self.assertEqual(log.read_text().split(), ["initialize", "initialized", "account/rateLimits/read"])

    def test_a_refusal_or_silence_ends(self):
        with self.assertRaises(OSError):
            usage_mod.codex_limits(self.program('print(json.dumps({"id": 1, "error": {}}), flush=True); sys.stdin.read()'))
        with self.assertRaises(OSError):
            usage_mod.codex_limits(self.program("time.sleep(30)"), timeout=1)


class PlanUsage(LedgerCase):
    def setUp(self):
        super().setUp()
        for agent in ("agt_main", "agt_pmone", "agt_work", "agt_pmtwo"):
            self.studio.update(agent, provider="claude")
        self.usage = self.host.usage
        self.usage.clock = lambda: self.now[0]

    def reading(self, agent, five=None, week=None, *, at=None, resets=None):
        folder = self.host.state_root / "agents" / agent
        folder.mkdir(parents=True, exist_ok=True)
        resets = resets if resets is not None else self.now[0] + 3 * 3600
        usage_mod.record(status_json(five, week, resets=resets), folder / usage_mod.FILE,
                         now=self.now[0] if at is None else at)

    def test_status_window_is_session_scoped_and_independent_of_plan(self):
        agent = self.studio.update("agt_main", session="11223344")
        folder = self.host.state_root / "agents" / agent["id"]
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / usage_mod.FILE
        raw = json.dumps({"session_id": "11223344-abc", "context_window": {"context_window_size": 1000000},
                          "irrelevant": "ignore me"})
        usage_mod.record(raw, path, now=self.now[0])
        self.assertFalse(path.exists())
        snapshot = (folder / usage_mod.WINDOW_FILE).read_text()
        self.assertNotIn("11223344", snapshot)
        self.assertNotIn("ignore me", snapshot)
        self.assertEqual(self.usage.context_window(agent), 1000000)
        self.assertIsNone(self.usage.context_window({**agent, "session": "44332211"}))
        self.assertIsNone(self.usage.context_window(agent, self.now[0] + usage_mod.STALE_AFTER + 1))
        self.host.check_context(agent["id"], measure=lambda _: (140000, 200000), now=self.now[0])
        context = self.studio.agent(agent["id"])["context"]
        self.assertTrue(context["window_reported"])
        self.assertEqual(context["window"], 1000000)
        self.assertFalse(self.host.at_task_boundary(agent["id"], measure=lambda _: (140000, 200000)))

    def test_the_newest_fresh_reading_counts_and_a_passed_window_drops(self):
        self.assertIsNone(self.usage.latest())
        self.reading("agt_pmone", 40, 50, at=self.now[0] - 600)
        self.reading("agt_work", 60, 70)
        self.assertEqual(self.usage.latest()["five_hour"]["used"], 60)
        self.reading("agt_work", 60, 70, at=self.now[0] - usage_mod.STALE_AFTER - 1)
        self.assertEqual(self.usage.latest()["five_hour"]["used"], 40, "a stale reading says nothing")
        self.reading("agt_pmone", 99, None, resets=self.now[0] - 1)
        self.assertIsNone(self.usage.latest(), "a window past its reset is gone")
        self.reading("agt_pmone", 23, 41)
        self.assertEqual(self.usage.latest()["five_hour"]["used"], 23)

    def test_owner_report_distinguishes_missing_from_zero_and_drops_expired_usage(self):
        self.reading("agt_main", 0, 42)
        report = self.usage.report(["claude", "codex", "gemini"])
        self.assertEqual(report["claude"]["five_hour"]["used"], 0)
        self.assertEqual(report["claude"]["seven_day"]["used"], 42)
        self.assertIsNone(report["codex"])
        self.assertIsNone(report["gemini"])
        self.now[0] += usage_mod.STALE_AFTER + 1
        self.assertIsNone(self.usage.report(["claude"])["claude"])
        self.reading("agt_main", 80, None, resets=self.now[0] - 1)
        self.assertIsNone(self.usage.report(["claude"])["claude"])

    def test_codex_answers_for_the_whole_account_and_its_answer_runs_out(self):
        asked = []
        def says(now):
            asked.append(now)
            self.assertEqual(self.usage.unheard(), len(asked) == 1)
            if len(asked) == 2:
                raise OSError("offline")
            return usage_mod.codex_reading(answer(96, resets=self.now[0] + 4 * 3600), now)
        self.host.adapters = {"codex": mock.Mock(plan_limits=says), "claude": mock.Mock(spec=["start"])}
        for _ in range(3):
            self.usage.ask(["claude", "codex", "gemini"], wait=True)
        self.assertEqual(len(asked), 1, "not again at once")
        self.assertFalse(self.usage.unheard())
        self.assertEqual(self.usage.latest("codex")["five_hour"]["used"], 96)
        self.assertTrue(self.usage.hold("codex").startswith("the Codex plan's 5-hour limit is 96% used"))
        self.assertIsNone(self.usage.latest("claude"), "one brand never speaks for another")
        self.now[0] += usage_mod.ASK_EVERY
        self.usage.ask(["codex"], wait=True)
        self.assertEqual(self.usage.latest("codex")["seven_day"]["used"], 39, "one missed answer keeps the last")
        self.now[0] += usage_mod.TOLD_FOR
        self.assertIsNone(self.usage.latest("codex"))
        self.usage.ask(["codex"], wait=True)
        self.assertEqual(len(asked), 3)

    def test_claude_says_what_its_own_app_shows_with_the_limit_of_a_single_model(self):
        limits = {"five_hour": {"utilization": 17, "resets_at": "2026-12-31T05:00:00+00:00"}, "seven_day_opus": None,
                  "seven_day": {"utilization": 26, "resets_at": "2027-01-03T05:00:00Z"},
                  "limits": [{"group": "weekly", "percent": 26, "scope": None},
                             {"group": "weekly", "percent": 30, "resets_at": None, "scope": {"model": {"display_name": "Fable"}}}]}
        lines = lambda response: "\n".join(json.dumps(line) for line in (
            {"type": "control_response", "response": {"request_id": "models", "response": {"models": []}}},
            {"type": "control_response", "response": {"request_id": "usage", **response}}))
        def asked(response):
            run = mock.Mock(return_value=mock.Mock(code=0, out=lines(response)))
            reading = providers.ClaudeCLI(run, "claude").plan_limits(5)
            said = [json.loads(line) for line in run.call_args.kwargs["say"].splitlines()]
            self.assertEqual({line["type"] for line in said}, {"control_request"}, "no message, so no model runs")
            return reading
        self.assertEqual(asked({"response": {"rate_limits": limits}}), {
            "at": 5, "five_hour": {"used": 17.0, "resets_at": 1798693200.0}, "seven_day": {"used": 26.0, "resets_at": 1798952400.0},
            "models": [{"name": "Fable", "used": 30.0, "resets_at": None}]})
        for unknown in ({"error": "unknown request"}, {"response": {"rate_limits": None}}, {"response": None}):
            self.assertIsNone(asked(unknown))

    def test_a_reply_since_claudes_own_answer_adds_to_it_and_never_takes_away(self):
        until = self.now[0] + 3600
        own = {"five_hour": {"used": 40.0, "resets_at": until}, "models": [{"name": "Fable", "used": 30.0, "resets_at": until}]}
        self.host.adapters = {"claude": mock.Mock(plan_limits=lambda now: {"at": now, **own})}
        self.reading("agt_main", 16, 25, resets=until)
        self.now[0] += 60
        self.usage.ask(["claude"], wait=True)
        self.assertEqual(self.usage.latest()["five_hour"]["used"], 40, "an older reply says nothing new")
        self.now[0] += 60
        self.reading("agt_main", 38, 25, resets=until)
        self.assertEqual(self.usage.latest()["five_hour"]["used"], 40, "a session can be behind the account")
        self.reading("agt_main", 44, 25, resets=until)
        latest = self.usage.latest()
        self.assertEqual((latest["five_hour"]["used"], latest["models"][0]["name"]), (44, "Fable"))

    def test_a_brand_nobody_runs_on_is_asked_less_often_so_the_owner_still_sees_what_is_left(self):
        asked = []
        self.host.adapters = {"claude": mock.Mock(spec=["start"]), "codex": mock.Mock(spec=["plan_limits"], plan_limits=lambda now: asked.append(now))}
        def after(seconds):
            self.now[0] += seconds
            self.host._ask_plans()
            for thread in threading.enumerate():
                if thread.name == "takama-plan":
                    thread.join()
            return len(asked)
        with mock.patch.object(self.host, "brands_in_use", return_value=["claude"]) as used:
            self.assertEqual([after(0), after(usage_mod.ASK_EVERY), after(usage_mod.ASK_UNUSED)], [1, 1, 2])
            used.return_value = ["codex"]
            self.assertEqual(after(usage_mod.ASK_EVERY), 3)

    def test_a_run_holds_its_continues_near_a_limit_and_robin_can_still_continue(self):
        self.tool("agt_pmone", action="add", text="Three hero stills")
        self.keeper.set_run("portfolio", 8, by="Robin")
        self.store.commit({"agent_turns": {"agt_pmone": []}})
        self.reading("agt_main", 96, 50)
        self.assertTrue(self.keeper.why_not("portfolio").startswith("the Claude plan's 5-hour limit is 96% used"))
        self.assertEqual(self.keeper.tick(force=True), [])
        self.assertTrue(self.keeper.continue_now("portfolio"), "Robin's own choice goes past it")
        self.reading("agt_main", 50, 50)
        self.now[0] += 3600
        self.assertIsNone(self.keeper.why_not("portfolio"))

    def test_a_usage_limit_cooldown_waits_for_the_full_windows_own_reset(self):
        self.reading("agt_pmone", 100, 60, resets=self.now[0] + 3 * 3600)
        before = time.time()
        self.usage.clock = time.time
        self.reading("agt_pmone", 100, 60, at=before, resets=before + 3 * 3600)
        self.studio.turn_ended("agt_pmone", ok=False, error="Claude usage limit reached. Your limit resets 5pm.")
        until = self.studio.agent("agt_pmone")["cooldown"]["until"]
        self.assertAlmostEqual(until, before + 3 * 3600 + 60, delta=5)

    def test_past_eighty_percent_weekly_is_one_card_and_robin_can_slow_every_run(self):
        self.keeper.set_run("portfolio", 8, by="Robin")
        self.reading("agt_main", 30, 82)
        signals = self.host.signals
        self.assertEqual(signals.tick(force=True), ["plan:usage"])
        self.assertEqual(signals.tick(force=True), [], "once per weekly window")
        card = [e for e in self.studio.book.entries(self.studio.desk_thread())
                if e["from"] == studio_mod.HOST_SENDER and e["kind"] == "decision"][0]
        self.assertIn("82% of its weekly limit", self.studio.book.texts(card["thread"])[card["id"]])
        self.studio.robin_decide(card["id"], card["options"].index(signals_mod.SLOW_ALL))
        self.assertEqual(self.keeper.per_day(), signals_mod.SLOWED_PER_DAY)
        self.assertEqual(self.keeper.run_view("portfolio")["continues_per_day"], signals_mod.SLOWED_PER_DAY)
        self.reading("agt_main", 5, 3)
        signals.tick(force=True)
        self.assertEqual(self.keeper.per_day(), self.keeper.nudges_per_day, "back to the normal pace")

    def test_no_wake_while_workers_are_on_every_open_item(self):
        self.tool("agt_pmone", action="add", text="Three hero stills")
        self.keeper.set_run("portfolio", 8, by="Robin")
        self.store.commit({"agent_turns": {"agt_pmone": []}})
        self.tool("agt_work", action="update", item="L1", status="doing")
        self.studio.update("agt_work", busy=True)
        self.assertEqual(self.keeper.why_not("portfolio"), "its workers are on every open item")
        self.studio.update("agt_work", busy=False)
        self.assertIsNone(self.keeper.why_not("portfolio"))

    def test_an_item_remembers_the_session_that_moved_it(self):
        self.tool("agt_pmone", action="add", text="Three hero stills")
        self.tool("agt_work", action="update", item="L1", status="ready", evidence="Projects/Portfolio/a.png")
        self.assertEqual(self.keeper._book("portfolio")["items"]["L1"]["session"], "s-wk")


if __name__ == "__main__":
    unittest.main()
