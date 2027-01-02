"""Hermes as a tool-less, call-capped seat for text work.

Offline: a fake runner stands in for every ``hermes`` process, and no test reads ``~/.hermes``.
"""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from core import costs
from agents import grants
from studio import launch
from agents import provider_registry
from agents import providers
from host_case import HostCase
from test_hermes import FakeRunner


def hermes(root, out="A tighter title: Serve, Held.", verified=True, day="2026-11-11"):
    run = FakeRunner(out=out)
    adapter = providers.HermesCLI(run=run, binary="/opt/bin/hermes", toolless_verified=verified,
                                  calls=costs.HermesCalls(Path(root) / "hermes-calls.json", today=lambda: day))
    return adapter, run


class TheCanary(unittest.TestCase):
    """Fails if the Hermes command ever carries anything but the tool-less options."""

    ALLOWED = ["chat", "--query-file", "<file>", "--oneshot", "-Q", "-t", "todo", "--max-turns", "2",
               "--run-budget", "90"]

    def test_the_command_is_exactly_the_toolless_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, run = hermes(tmp)
            folder = os.path.realpath(tmp)
            session = adapter.start(providers.LaunchSpec(name="w", cwd=folder, prompt="hi",
                                                         flags=["--takama-queries", folder], task="task:agt_x"))
            adapter.deliver(session, "again", cwd=folder, flags=["--takama-queries", folder], task="task:agt_x")
            for call in run.calls:
                argv = list(call["argv"])
                self.assertEqual(argv[0], "/opt/bin/hermes")
                shape = ["<file>" if a.startswith(folder + os.sep) else a for a in argv[1:]]
                self.assertEqual(shape, self.ALLOWED)
                self.assertNotIn("env", call)

    def test_the_constants_are_the_toolless_ones(self):
        self.assertEqual((providers.HermesCLI.TOOLSET, providers.HermesCLI.MAX_TURNS, providers.HermesCLI.RUN_BUDGET),
                         ("todo", "2", "90"))


class SwitchOff(unittest.TestCase):
    def test_with_the_switch_false_every_entry_point_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, run = hermes(tmp, verified=False)
            folder = os.path.realpath(tmp)
            flags = ["--takama-queries", folder]
            for call in (lambda: adapter.start(providers.LaunchSpec(name="w", cwd=folder, prompt="p", flags=flags)),
                         lambda: adapter.deliver("ds-x", "n", cwd=folder, flags=flags, task="task:1")):
                with self.assertRaises(providers.ProviderError) as caught:
                    call()
                self.assertEqual(str(caught.exception), providers.HermesCLI.BLOCKED)
            self.assertEqual(run.calls, [])
            self.assertFalse((Path(tmp) / "hermes-calls.json").exists())


class Buckets(unittest.TestCase):
    def test_each_seat_counts_in_its_own_task(self):
        self.assertEqual(costs.task("agt_h"), "task:agt_h")
        self.assertNotEqual(costs.task("agt_h"), costs.task("agt_c"))

    def test_a_task_bucket_reads_for_this_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            counter = costs.HermesCalls(Path(tmp) / "c.json", today=lambda: "2026-11-11")
            for _ in range(3):
                counter.take("task:agt_h", "ds-1")
            with self.assertRaises(costs.CapReached) as caught:
                counter.take("task:agt_h", "ds-1")
            self.assertEqual(str(caught.exception), "Hermes has used its 3 calls for this task.")
            counter.take("task:agt_other", "ds-2")

    def test_the_card_says_paid_in_plain_words(self):
        self.assertEqual(providers.HermesCLI.CARD_NOTE,
                         "Hermes is paid by use: up to 3 calls for this task.")

    def test_policy_rebuilds_every_seat_saved_under_older_flags(self):
        self.assertGreaterEqual(grants.POLICY, 9)
        self.assertGreaterEqual(launch.POLICY, 9)


class Fixture(HostCase):
    def hermes_seat(self, out="A tighter title: Serve, Held."):
        root = Path(self.tmp.name)
        self.hermes, self.run = hermes(root, out=out)
        self.host.adapters["hermes"] = self.hermes
        self.studio.deliverer.providers["hermes"] = self.hermes
        self.queries = root / "queries"
        self.queries.mkdir(exist_ok=True)
        self.studio.register("agt_pmlead1", name="Portfolio PM", role="pm", world="portfolio", provider="codex",
                             session="p", parent="agt_main")
        self.studio.register("agt_herm001", name="Copy", role="worker", world="portfolio", provider="hermes",
                             session="ds-1", parent="agt_pmlead1")
        self.studio.update("agt_herm001", flags=["--takama-queries", os.path.realpath(self.queries)],
                           cwd=os.path.realpath(root), policy=launch.POLICY)

    def pump_until(self, agent, check, timeout=5.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.studio.pump(agent)
            if check():
                return True
            time.sleep(0.02)
        return check()

    def reports(self):
        return [e for e in self.store.tables.get("thread_entries", {}).values()
                if e.get("from") == "agt_herm001" and e.get("kind") == "report"]


class TextWorkEndToEnd(Fixture):
    def test_a_pm_asks_hermes_for_text_work_and_its_reply_is_posted_as_its_report(self):
        self.hermes_seat()
        brief = "Give me three titles for the serve stills. The brief: square, late light, no crowd."
        self.host.call_tool("agt_pmlead1", "assign", {"worker": "agt_herm001", "brief": brief})
        self.assertTrue(self.pump_until("agt_herm001", lambda: bool(self.reports())), self.activity())
        self.assertEqual(len(self.run.queries), 1)
        sent = self.run.queries[0]
        self.assertIn(brief, sent)
        self.assertIn("from Portfolio PM", sent)
        self.assertIn("you cannot see them", sent)
        self.assertNotIn("takama read tool", sent)
        report = self.reports()[0]
        self.assertEqual(report["to"], ["agt_pmlead1"])
        self.assertIn("Serve, Held", report["text"])
        self.assertEqual(self.hermes.calls.counts("task:agt_herm001")["task"], 1)
        self.assertEqual(list(self.queries.iterdir()), [], "the query file is gone")

    def test_a_cap_refusal_is_one_plain_line_and_pauses_the_seat_without_a_retry_loop(self):
        self.hermes_seat()
        for _ in range(3):
            self.hermes.calls.take("task:agt_herm001", "ds-1")
        self.host.call_tool("agt_pmlead1", "assign", {"worker": "agt_herm001", "brief": "One more title."})
        self.assertTrue(self.pump_until("agt_herm001", lambda: bool(self.studio.agent("agt_herm001").get("paused"))))
        self.assertEqual(self.run.calls, [], "no process for a refused call")
        agent = self.studio.agent("agt_herm001")
        self.assertIn("Hermes has used its 3 calls for this task.", agent["paused"])
        self.assertFalse(agent.get("held_uncertain"), "nothing was sent, so nothing is uncertain")
        self.assertFalse(agent.get("failed"))
        lines = [t for t in self.activity() if "Hermes has used its 3 calls" in t]
        self.assertEqual(len(lines), 1, lines)
        self.assertNotIn("Traceback", lines[0])
        for _ in range(5):
            self.assertIsNone(self.studio.pump("agt_herm001"))
        self.assertEqual(self.run.calls, [])

    def test_a_project_lead_on_hermes_is_refused_before_any_call(self):
        self.hermes_seat()
        with self.assertRaises(ValueError) as caught:
            launch.launch(self.studio, self.host.tokens, agent_id="agt_hpm0001", name="Hermes PM", role="pm",
                          world="portfolio", provider="hermes", adapter=self.hermes, vault=self.vault,
                          state_root=Path(self.tmp.name) / "state-root", host_url="http://127.0.0.1:1", task="Lead.")
        self.assertIn("Project leads need TAKAMA tools", str(caught.exception))
        self.assertEqual(self.run.calls, [])

    def test_a_hermes_start_gets_its_own_brief_with_no_vault_paths_and_counts_in_its_task(self):
        self.hermes_seat()
        state = Path(self.tmp.name) / "state-root"
        launch.launch(self.studio, self.host.tokens, agent_id="agt_herm002", name="Second opinion", role="worker",
                      world="portfolio", provider="hermes", adapter=self.hermes, vault=self.vault, state_root=state,
                      host_url="http://127.0.0.1:1", task="Critique this plan: shoot at dusk, three angles.",
                      parent="agt_pmlead1", grant_paths=None)
        prompt = self.run.queries[0]
        self.assertIn("Critique this plan", prompt)
        self.assertIn("You have no tools", prompt)
        for leak in (str(self.vault), "AGENTS.md", "packet", "takama tools: peers", "handoff"):
            self.assertNotIn(leak, prompt)
        self.assertEqual(self.hermes.calls.counts("task:agt_herm002")["task"], 1)
        self.assertEqual(self.studio.agent("agt_herm002")["policy"], launch.POLICY)


class Roster(unittest.TestCase):
    def test_hermes_is_paid_for_both_main_and_worker_on_the_roster(self):
        entry = provider_registry.require("hermes")
        self.assertEqual((entry["cost"], entry["roles"], entry["kits"]), ("pay-per-use", ["main", "worker"], []))
        charter = json.loads((provider_registry.ROOT / "charter.json").read_text(encoding="utf-8"))
        self.assertNotIn("hermes", charter.get("providers", []), "a Hermes seat always asks Robin on a card")


if __name__ == "__main__":
    unittest.main()
