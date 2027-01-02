"""The Playground: admission, persistence, failures and its two private transports. No real CLIs."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, mock

from resident import playground
from resident import playground_cli as cli
from studio import studio
import test_spatial


class PlaygroundTests(TestCase):
    def setUp(self):
        self.f = test_spatial.SpaceTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.tasks = []
        self.now = 1800057600
        self.host = SimpleNamespace(studio=self.f.s, _waking={}, stop_event=mock.Mock(), usage=mock.Mock(),
                                    pool=SimpleNamespace(submit=lambda fn, *args: self.tasks.append((fn, args))))
        self.host.stop_event.is_set.return_value = False
        self.host.usage.hold.return_value = None
        self.runner = mock.Mock()
        self.runner.status.return_value = None
        self.runner.balance.return_value = {"currency": "USD", "total": 20.79, "granted": 7.9,
                                           "topped_up": 12.88, "available": True}
        self.runner.run.return_value = (json.dumps(dict(question="How dark?", note="A red shadow",
                                                       next="Try green", reply="Later")), 5000)
        self.g = self.make()

    def make(self):
        return playground.Playground(self.host, self.runner, clock=lambda: self.now, idle=lambda: True)

    def owner(self, **fields):
        return self.g.owner({"playground": True, **fields})

    def drain(self):
        while self.tasks:
            fn, args = self.tasks.pop(0)
            fn(*args)

    def test_view_reports_hermes_balance(self):
        self.assertEqual(self.owner()["balance"]["currency"], "USD")
        self.assertEqual(self.owner()["balance"]["total"], 20.79)
        self.runner.balance.side_effect = RuntimeError("bad key")
        self.assertIsNone(self.owner()["balance"])

    def test_pair_and_once_only_exchange(self):
        self.assertFalse(self.owner()["on"])
        self.g.tick()
        self.assertFalse(self.tasks)
        self.owner(seed="Twilight")
        self.owner(on=True)
        self.g.tick()
        self.g.tick()
        self.assertEqual(len(self.tasks), 1)
        self.drain()
        self.assertEqual(self.runner.run.call_args.args[0], "hermes")
        self.assertIn("Twilight", self.runner.run.call_args.args[1])
        self.assertNotIn("Projects/", self.runner.run.call_args.args[1])
        self.g.tick()
        self.assertFalse(self.tasks)
        self.now += playground.INTERVAL
        self.g.tick()
        self.drain()
        self.assertEqual(self.runner.run.call_args.args[0], "codex")
        self.assertIn("A red shadow", self.runner.run.call_args.args[1])
        self.g = self.make()
        for k in playground.SEATS:
            self.owner(run=k)
            self.drain()
            with self.assertRaises(studio.ToolError):
                self.owner(run=k)
        self.assertEqual(self.owner()["used"], 20000)
        replies = [s["reply"] for a in self.owner()["agents"] for s in a["steps"] if s["reply"]]
        self.assertEqual(replies, ["Later"])
        self.now += 86400
        self.assertEqual(self.owner()["used"], 0)
        self.assertEqual(self.owner()["agents"][0]["question"], "How dark?")

    def test_a_local_composition_can_be_revised_and_rejects_unsafe_values(self):
        study = dict(question="How dark?", note="Move the highlight", next="Increase contrast",
                     visual={"palette": ["#1A283F", "#D58021"], "shapes": [[10, 20, 22, 65, 1]]})
        self.runner.run.return_value = (json.dumps(study), 120)
        self.owner(run="codex")
        self.drain()
        first = self.owner()["agents"][1]["steps"][0]["visual"]
        self.assertEqual(first["palette"], ["#1a283f", "#d58021"])
        study["visual"]["shapes"][0][0] = 20
        self.runner.run.return_value = (json.dumps(study), 120)
        self.owner(run="codex")
        self.drain()
        self.assertIn('"shapes": [[10, 20, 22, 65, 1]]', self.runner.run.call_args.args[1])
        self.assertEqual(self.owner()["agents"][1]["steps"][-1]["visual"]["shapes"][0][0], 20)
        for visual in ({"palette": ["#000000", "url(https://example.invalid)"]},
                       {"palette": first["palette"], "shapes": [[90, 0, 20, 25, 1]]},
                       {"palette": first["palette"], "shapes": [[0, 0, True, 25, 1]]}):
            with self.subTest(visual=visual):
                self.assertNotIn("visual", playground._study(json.dumps({**study, "visual": visual}), False, self.now))

    def test_work_idle_and_explicit_holds(self):
        self.owner(on=True)
        self.g.idle = lambda: False
        self.g.tick()
        self.drain()
        self.runner.run.assert_not_called()
        self.host._waking["a"] = "desk"
        with self.assertRaises(studio.ToolError):
            self.owner(run="codex")
        self.host._waking.clear()
        self.host.usage.hold.return_value = "Plan held"
        with self.assertRaises(studio.ToolError):
            self.owner(run="hermes")
        self.host.usage.hold.return_value = None
        self.runner.status.return_value = "Sign in"
        with self.assertRaises(studio.ToolError):
            self.owner(run="hermes")
        self.assertFalse(self.tasks)
        self.assertEqual(self.owner()["agents"][0]["today"], 0)

    def test_launch_setting_takes_effect_on_restart_even_when_mac_is_active(self):
        self.assertFalse(self.owner()["at_start"])
        self.assertTrue(self.owner(at_start=True)["at_start"])
        self.g.tick()
        self.assertFalse(self.tasks)

        self.g = self.make()
        self.g.idle = lambda: False
        self.assertTrue(self.owner()["startup_pending"])
        self.runner.status.side_effect = lambda seat, **kw: "Sign in" if seat == "hermes" else None
        self.g.tick()
        self.g.tick()
        self.drain()
        self.runner.run.assert_called_once()
        self.assertEqual(self.runner.run.call_args.args[0], "codex")
        self.assertFalse(self.owner()["startup_pending"])
        self.assertEqual(self.owner()["used"], 5000)
        self.now += playground.INTERVAL
        self.g.tick()
        self.assertFalse(self.tasks)

    def test_launch_respects_cooldown_usage_holds_and_switching_off(self):
        self.owner(run="codex")
        self.drain()
        self.owner(at_start=True)
        self.g = self.make()
        self.g.tick()
        self.assertFalse(self.tasks)
        self.now += playground.INTERVAL
        self.host.usage.hold.return_value = "Plan held"
        self.g.tick()
        self.assertFalse(self.tasks)
        self.host.usage.hold.return_value = None
        self.g.tick()
        self.assertEqual(len(self.tasks), 1)
        self.assertFalse(self.owner(at_start=False)["startup_pending"])
        self.drain()
        self.runner.run.assert_called_once()

    def test_serial_restart_and_changing_settings(self):
        self.owner(run="hermes")
        with self.assertRaises(studio.ToolError):
            self.owner(run="codex")
        self.assertFalse(self.make().view()["agents"][1]["ready"])
        self.owner(seed="new")
        self.drain()
        self.assertEqual(self.owner()["seed"], "new")
        self.assertTrue(self.owner()["agents"][1]["ready"])

    def test_no_meter_no_next_turn(self):
        self.runner.run.return_value = ("{}", None)
        self.owner(run="hermes")
        self.drain()
        self.g = self.make()
        self.assertIn("unconfirmed", self.owner()["why"])
        self.assertFalse(self.owner()["agents"][0]["steps"])
        with self.assertRaises(studio.ToolError):
            self.owner(run="codex")

    def test_threshold(self):
        text, _ = self.runner.run.return_value
        self.runner.run.return_value = (text, 26000)
        self.owner(run="codex")
        self.drain()
        self.assertEqual(self.owner()["used"], 26000)
        with self.assertRaises(studio.ToolError):
            self.owner(run="hermes")

    def test_invalid_actions(self):
        for request in ({"run": "main"}, {"agent": "a"}, {"seed": "x"*301}, {"on": 1}, {"at_start": 1},
                        {"run": "codex", "provider": "custom"}):
            with self.assertRaises(studio.ToolError):
                self.owner(**request)


class SubscriptionTests(TestCase):
    @mock.patch("resident.playground_cli.subprocess.run")
    def test_no_key_fallback(self, run):
        run.return_value = SimpleNamespace(returncode=0, stdout=b"Logged in using an API key", stderr=b"")
        with mock.patch("resident.playground_cli.Path.is_file", return_value=True):
            self.assertTrue(cli.check("codex"))
            run.return_value.stdout = b"Logged in using ChatGPT"
            self.assertIsNone(cli.check("codex"))

    def test_hermes_profile_and_auxiliary_usage(self):
        def invoke(argv, **kwargs):
            self.assertEqual(argv[1:3], ["-p", "aki-explorer"])
            self.assertIn("--safe-mode", argv)
            self.assertIn("deepseek", argv)
            self.assertEqual(argv[argv.index("--model")+1], "deepseek-flash")
            self.assertEqual(argv[argv.index("-t")+1], "todo")
            self.assertNotIn("my study", argv)
            self.assertEqual(kwargs["input"], "my study")
            Path(argv[argv.index("--usage-file")+1]).write_text(json.dumps({
                "provider": "deepseek", "total_tokens": 400, "total_including_auxiliary": {"total_tokens": 500}}))
            return SimpleNamespace(stdout="ok")
        with mock.patch("resident.playground_cli.subprocess.run", side_effect=invoke):
            self.assertEqual(cli.Subscriptions("/vault").run("hermes", "my study"), ("ok", 500))

    @mock.patch("resident.playground_cli.balance")
    def test_deepseek_balance_is_read_only_and_cached(self, read):
        read.return_value = {"currency": "USD", "total": 12.5, "granted": 0, "topped_up": 12.5, "available": True}
        runner = cli.Subscriptions("/vault")
        self.assertEqual(runner.balance()["total"], 12.5)
        self.assertEqual(runner.balance()["total"], 12.5)
        self.assertEqual(read.call_count, 1)
        read.side_effect = OSError("offline")
        self.assertEqual(cli.Subscriptions("/vault").balance(), None)

    @mock.patch("resident.playground_cli.subprocess.run")
    def test_codex_private_ephemeral_turn(self, run):
        run.return_value.stdout = '\n'.join(map(json.dumps, [
            {"type": "item.completed", "item": {"type": "agent_message", "text": "result"}},
            {"type": "turn.completed", "usage": {"input_tokens": 400, "output_tokens": 50}}]))
        self.assertEqual(cli.Subscriptions("/vault").run("codex", "private"), ("result", 450))
        argv = run.call_args.args[0]
        self.assertIn("--ignore-user-config", argv)
        self.assertIn("--ephemeral", argv)
        self.assertIn('forced_login_method="chatgpt"', argv)
        self.assertIn("/vault", argv[2])
        self.assertNotIn("private", argv)
        self.assertFalse(any("KEY" in k or "TOKEN" in k for k in run.call_args.kwargs["env"]))
