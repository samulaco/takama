"""Hermes as a tool-less seat, offline: a fake runner answers, and no test runs ``hermes`` or reads ``~/.hermes``."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from core import costs
from agents import provider_registry
from agents import providers


class FakeRunner:
    """Records each command and the query file's text at the moment of the call."""

    def __init__(self, out="The second take holds the light best.", code=0):
        self.calls, self.queries, self.out, self.code = [], [], out, code

    def __call__(self, argv, **kwargs):
        self.calls.append({"argv": list(argv), **kwargs})
        query = argv[argv.index("--query-file") + 1]
        self.queries.append(Path(query).read_text(encoding="utf-8"))
        return providers.Completed(self.code, self.out, "")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(os.path.realpath(self.tmp.name))
        self.queries = self.root / "agents" / "agt_h1" / "queries"
        self.queries.mkdir(parents=True)
        self.flags = ["--takama-queries", str(self.queries)]
        self.day = "2026-11-10"
        self.calls_file = self.root / "hermes-calls.json"

    def tearDown(self):
        self.tmp.cleanup()

    def counter(self):
        return costs.HermesCalls(self.calls_file, today=lambda: self.day)

    def adapter(self, verified=True, run=None, counter=None):
        self.run = run or FakeRunner()
        return providers.HermesCLI(run=self.run, binary="/opt/bin/hermes", toolless_verified=verified,
                                   calls=counter or self.counter())

    def spec(self, prompt="Critique these three takes.", **extra):
        return providers.LaunchSpec(name="critic", cwd=str(self.root), prompt=prompt, flags=self.flags, **extra)


# -- the command -----------------------------------------------------------------------------------

class TheCommand(Base):
    def test_the_command_carries_exactly_the_toolless_options_and_a_query_file(self):
        hermes = self.adapter()
        hermes.start(self.spec())
        argv = self.run.calls[0]["argv"]
        query = argv[3]
        self.assertEqual(argv, ["/opt/bin/hermes", "chat", "--query-file", query, "--oneshot", "-Q", "-t", "todo",
                                "--max-turns", "2", "--run-budget", "90"])
        self.assertTrue(query.startswith(str(self.queries) + os.sep))
        self.assertTrue(os.path.isabs(query))

    def test_no_prompt_text_on_the_command_line_and_the_file_is_gone_after(self):
        hermes = self.adapter()
        secret_ish = "Critique take 7: the umbrella scene, brief words only"
        session = hermes.start(self.spec(prompt=secret_ish))
        hermes.deliver(session, "Second message, also only in a file", cwd=str(self.root), flags=self.flags)
        for call in self.run.calls:
            joined = " ".join(call["argv"])
            self.assertNotIn("umbrella", joined)
            self.assertNotIn("Second message", joined)
        self.assertEqual(self.run.queries, [secret_ish, "Second message, also only in a file"])
        self.assertEqual(list(self.queries.iterdir()), [], "query files are removed after each call")

    def test_never_yolo_another_toolset_a_profile_or_a_resume(self):
        hermes = self.adapter()
        session = hermes.start(self.spec())
        hermes.deliver(session, "again", cwd=str(self.root), flags=self.flags)
        for call in self.run.calls:
            argv = call["argv"]
            for banned in ("--yolo", "-p", "--profile", "--resume", "-q", "-z", "-m", "--model", "file", "takama"):
                self.assertNotIn(banned, argv)
            self.assertEqual(argv.count("-t"), 1)
        self.assertTrue(session.startswith("ds-"), "TAKAMA's own id: Hermes keeps no session")

    def test_unexpected_options_raise_before_any_process(self):
        hermes = self.adapter()
        bad = [
            [],
            ["--yolo"],
            ["--takama-queries", str(self.queries), "--yolo"],
            ["--takama-queries", str(self.queries), "-t", "file,todo,takama"],
            ["--takama-sandbox", "/a/hermes.sb", "--takama-tmp", "/a/tmp", "-p", "takamaabc", "-t", "file,todo,takama"],
            ["-p", "default", "--takama-queries", str(self.queries)],
            ["--takama-queries", "relative/folder"],
            ["--takama-queries", "-t"],
            ["--takama-queries", str(self.queries) + "/../x"],
        ]
        for flags in bad:
            with self.assertRaises(providers.ProviderError, msg=str(flags)):
                hermes.deliver("ds-x", "hi", cwd=str(self.root), flags=flags)
            with self.assertRaises(providers.ProviderError, msg=str(flags)):
                hermes.start(providers.LaunchSpec(name="c", cwd=str(self.root), prompt="hi", flags=flags))
        with self.assertRaises(providers.ProviderError):
            hermes.start(self.spec(model="deepseek-v4"))
        self.assertEqual(self.run.calls, [])
        self.assertEqual(self.counter().counts()["day"], 0, "a refused option is not counted")

    def test_the_finished_command_is_checked_again(self):
        hermes = self.adapter()
        hermes.TOOLSET = "file,todo"
        with self.assertRaises(providers.ProviderError):
            hermes.toolless_argv(str(self.queries / "q.txt"))
        with self.assertRaises(providers.ProviderError):
            self.adapter().toolless_argv("-t")


# -- the switch ------------------------------------------------------------------------------------

class TheSwitch(Base):
    def test_while_false_every_entry_point_refuses_with_the_paused_sentence(self):
        hermes = self.adapter(verified=False)
        self.assertEqual(hermes.blocked, providers.HermesCLI.BLOCKED)
        self.assertEqual(hermes.paused_reason, "it is switched off in providers.json")
        calls = {
            "start": lambda: hermes.start(self.spec()),
            "deliver": lambda: hermes.deliver("ds-x", "hi", cwd=str(self.root), flags=self.flags),
            "terminal": lambda: hermes.interactive_argv("ds-x", cwd=str(self.root), flags=self.flags),
            "attach": lambda: hermes.attach_command("ds-x"),
        }
        for name, call in calls.items():
            with self.assertRaises(providers.ProviderError, msg=name) as caught:
                call()
            self.assertEqual(str(caught.exception), providers.HermesCLI.BLOCKED, name)
        self.assertEqual(self.run.calls, [])
        self.assertFalse(self.calls_file.exists(), "nothing counted while paused")

    def test_clearing_blocked_by_hand_is_not_the_switch(self):
        hermes = self.adapter(verified=False)
        hermes.blocked = None
        with self.assertRaises(providers.ProviderError):
            hermes.start(self.spec())
        self.assertEqual(self.run.calls, [])

    def test_the_shipped_providers_json_has_the_switch_on(self):
        data = json.loads((provider_registry.ROOT / "providers.json").read_text(encoding="utf-8"))
        self.assertIs(data["hermes"]["toolless_verified"], True)
        self.assertIn("Set it to false to pause Hermes", data["hermes"]["_toolless_note"])
        self.assertTrue(providers.hermes_toolless_verified())
        default = providers.HermesCLI(run=FakeRunner(), binary="/opt/bin/hermes", calls=self.counter())
        self.assertIsNone(default.blocked)

    def test_only_a_literal_true_in_the_file_lifts_it(self):
        data = json.loads((provider_registry.ROOT / "providers.json").read_text(encoding="utf-8"))
        path = self.root / "providers.json"
        for value, expected in ((True, True), (False, False), ("true", False), (1, False), (None, False)):
            data["hermes"]["toolless_verified"] = value
            path.write_text(json.dumps(data))
            self.assertIs(providers.hermes_toolless_verified(path), expected, repr(value))
        del data["hermes"]["toolless_verified"]
        path.write_text(json.dumps(data))
        self.assertFalse(providers.hermes_toolless_verified(path))
        path.write_text("{ not json")
        self.assertFalse(providers.hermes_toolless_verified(path))
        self.assertFalse(providers.hermes_toolless_verified(self.root / "missing.json"))
        data["hermes"]["toolless_verified"] = True
        path.write_text(json.dumps(data))
        lifted = providers.HermesCLI(run=FakeRunner(), binary="/opt/bin/hermes", calls=self.counter(), switch_file=path)
        self.assertIsNone(lifted.blocked)

    def test_with_it_true_a_reply_is_kept_for_the_host_to_file(self):
        hermes = self.adapter()
        session = hermes.start(self.spec())
        self.assertEqual(hermes.take_reply(session), "The second take holds the light best.")
        self.assertIsNone(hermes.take_reply(session), "taken once")
        self.run.out = "Take B, for its silence."
        hermes.deliver(session, "Which one?", cwd=str(self.root), flags=self.flags)
        self.assertEqual(hermes.take_reply(session), "Take B, for its silence.")

    def test_a_failed_call_raises_and_leaves_no_reply(self):
        hermes = self.adapter(run=FakeRunner(out="", code=1))
        with self.assertRaises(providers.ProviderError):
            hermes.start(self.spec())
        self.assertEqual(hermes.replies, {})
        self.assertEqual(list(self.queries.iterdir()), [])


# -- the cap ---------------------------------------------------------------------------------------

class TheCap(Base):
    def test_the_fourth_call_in_a_task_is_refused_before_the_runner(self):
        hermes = self.adapter()
        session = hermes.start(self.spec(task="task:1"))
        hermes.deliver(session, "2", cwd=str(self.root), flags=self.flags, task="task:1")
        hermes.deliver(session, "3", cwd=str(self.root), flags=self.flags, task="task:1")
        self.assertEqual(len(self.run.calls), 3)
        with self.assertRaises(providers.ProviderError) as caught:
            hermes.deliver(session, "4", cwd=str(self.root), flags=self.flags, task="task:1")
        self.assertEqual(str(caught.exception), "Hermes has used its 3 calls for this task.")
        self.assertEqual(len(self.run.calls), 3)
        self.assertEqual(list(self.queries.iterdir()), [], "no query file written for a refused call")
        hermes.deliver(session, "new task", cwd=str(self.root), flags=self.flags, task="task:2")
        self.assertEqual(len(self.run.calls), 4)

    def test_the_thirteenth_call_in_a_day_is_refused_before_the_runner(self):
        hermes = self.adapter()
        for n in range(12):
            hermes.deliver("ds-s", str(n), cwd=str(self.root), flags=self.flags, task="task:" + str(n // 3))
        self.assertEqual(len(self.run.calls), 12)
        with self.assertRaises(providers.ProviderError) as caught:
            hermes.deliver("ds-s", "13", cwd=str(self.root), flags=self.flags, task="task:fresh")
        self.assertEqual(str(caught.exception), "Hermes has used its 12 calls for today.")
        self.assertEqual(len(self.run.calls), 12)
        self.day = "2026-11-11"
        hermes.deliver("ds-s", "next day", cwd=str(self.root), flags=self.flags, task="task:fresh")
        self.assertEqual(len(self.run.calls), 13)

    def test_calls_with_no_task_share_one_bucket_under_the_same_cap(self):
        hermes = self.adapter()
        for n in range(3):
            hermes.deliver("ds-s", str(n), cwd=str(self.root), flags=self.flags)
        with self.assertRaises(providers.ProviderError) as caught:
            hermes.deliver("ds-other", "4", cwd=str(self.root), flags=self.flags)
        self.assertEqual(str(caught.exception), "Hermes has used its 3 calls outside a task today.")
        self.assertEqual(len(self.run.calls), 3)

    def test_counts_survive_a_host_restart(self):
        first = self.adapter()
        first.start(self.spec(task="task:1"))
        first.deliver("ds-a", "2", cwd=str(self.root), flags=self.flags, task="task:1")
        second = self.adapter(counter=self.counter())
        second.deliver("ds-a", "3", cwd=str(self.root), flags=self.flags, task="task:1")
        with self.assertRaises(providers.ProviderError):
            second.deliver("ds-a", "4", cwd=str(self.root), flags=self.flags, task="task:1")
        self.assertEqual(self.counter().counts("task:1")["task"], 3)
        self.assertEqual(self.counter().counts()["day"], 3)
        self.assertEqual(oct(self.calls_file.stat().st_mode & 0o777), "0o600")

    def test_an_unreadable_count_refuses_every_call(self):
        self.calls_file.write_text("{ broken")
        hermes = self.adapter()
        with self.assertRaises(providers.ProviderError) as caught:
            hermes.start(self.spec(task="task:1"))
        self.assertIn("could not be read", str(caught.exception))
        self.assertEqual(self.run.calls, [])

    def test_a_crashed_call_still_counts(self):
        hermes = self.adapter(run=FakeRunner(out="", code=1))
        with self.assertRaises(providers.ProviderError):
            hermes.deliver("ds-a", "x", cwd=str(self.root), flags=self.flags, task="task:1")
        self.assertEqual(self.counter().counts("task:1")["task"], 1)

    def test_the_caps_are_named_in_one_place(self):
        self.assertEqual((costs.HERMES_CALLS_PER_TASK, costs.HERMES_CALLS_PER_DAY), (3, 12))
        counter = costs.HermesCalls(self.calls_file)
        self.assertEqual((counter.per_task, counter.per_day), (3, 12))


# -- the cost --------------------------------------------------------------------------------------

class TheCost(Base):
    def test_the_roster_bills_hermes_per_use_with_no_image_kits_or_pm(self):
        entry = provider_registry.require("hermes")
        self.assertEqual(entry["cost"], "pay-per-use")
        self.assertEqual(entry["kits"], [])
        self.assertEqual(entry["roles"], ["main", "worker"])

    def test_costs_never_guesses_hermes_tokens(self):
        self.assertIsNone(costs.session_total({"provider": "hermes", "session": "ds-a"}))


if __name__ == "__main__":
    unittest.main()
