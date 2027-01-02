"""The models and effort levels each brand offers: read from its own command, kept by the host, passed on at every start."""
import json
import subprocess
import unittest
import unittest.mock

from agents import provider_registry
from agents import providers
from core import studio_base
from studio import launch
import host as host_mod
from host_case import HostCase


def said(out, code=0):
    calls = []

    def run(argv, *, cwd=None, env=None, timeout=300, say=None):
        calls.append((argv, say))
        return providers.Completed(code, out, "")
    run.calls = calls
    return run


class Lists(unittest.TestCase):
    def test_claude_names_the_newest_of_each_kind_and_then_the_earlier_ones(self):
        answer = {"type": "control_response", "response": {"subtype": "success", "response": {
            "account": {"email": "someone@example.com"}, "models": [
                {"value": "default", "displayName": "Default (recommended)"}, {"value": "opus", "displayName": "Opus 9.1", "supportedEffortLevels": ["low", "max"]},
                {"value": "claude-opus-9", "displayName": "Opus 9", "overflow": True}, {"value": "sonnet"}]}}}
        run = said(json.dumps({"type": "system"}) + "\nnot json\n" + json.dumps(answer) + "\n")
        self.assertEqual(providers.ClaudeCLI(run=run, binary="/x/claude").models(), [
            {"id": "opus", "label": "Opus 9.1", "efforts": [{"id": "low"}, {"id": "max"}]},
            {"id": "claude-opus-9", "label": "Opus 9", "older": True, "efforts": []}, {"id": "sonnet", "label": "sonnet", "efforts": []}])
        argv, asked = run.calls[0]
        self.assertEqual(json.loads(asked)["request"], {"subtype": "initialize"}, "it opens the session and says nothing else")
        self.assertEqual(argv[argv.index("--setting-sources") + 1], "", "the owner's own hooks and settings stay out")

    def test_codex_lists_what_its_own_command_offers_in_its_order(self):
        run = said(json.dumps({"models": [
            {"slug": "second", "display_name": "Second", "visibility": "list", "priority": 2},
            {"slug": "hidden", "visibility": "hide", "priority": 0}, {"slug": "last", "visibility": "list"},
            {"slug": "first", "display_name": "First", "visibility": "list", "priority": 1,
             "supported_reasoning_levels": [{"effort": "ultra", "description": "Splits the work"}]}]}))
        self.assertEqual(providers.CodexCLI(run=run, binary="/x/codex").models(), [
            {"id": "first", "label": "First", "efforts": [{"id": "ultra", "about": "Splits the work"}]},
            {"id": "second", "label": "Second", "efforts": []}, {"id": "last", "label": "last", "efforts": []}])

    def test_a_command_that_fails_or_changed_its_answer_lists_nothing(self):
        def late(argv, **how):
            raise subprocess.TimeoutExpired(argv, 8)
        for brand in (providers.ClaudeCLI, providers.CodexCLI):
            for run in (said("", 1), said("not json"), said("[]"), said('{"models": 3}'), said('{"response": null}'), late):
                self.assertEqual(brand(run=run, binary="/x/y").models(), [])

    def test_only_names_that_can_be_started_are_kept(self):
        self.assertEqual(provider_registry.listed([{"id": "a", "label": "A" * 90}, {"id": "a"}, {"id": "-rf"}, {"id": None}, {"id": "b", "older": True}]),
                         [{"id": "a", "label": "A" * 60}, {"id": "b", "label": "b", "older": True}])
        kept = provider_registry.listed([{"id": "a", "efforts": [{"id": "high", "about": " Thinks\n longer "}, {"id": "high"}, {"id": '"; rm'}, {"id": None}]}])
        self.assertEqual(kept[0]["efforts"], [{"id": "high", "about": "Thinks longer"}])


class Offered(unittest.TestCase):
    def setUp(self):
        self.answers = [[{"id": "opus", "label": "Opus 9"}]]
        brand = unittest.mock.Mock(blocked=None, models=lambda: self.answers.pop(0))
        self.host = host_mod.Host.__new__(host_mod.Host)
        self.host.adapters = {"claude": brand}
        self.host.brand_models, self.host._models_at, self.host._models_lock = {}, {}, host_mod.threading.Lock()
        self.host.roster_status = {}

    def names(self):
        return [m["label"] for m in self.host.offered()["providers"][0]["models"]]

    def test_a_new_model_shows_by_itself_and_a_silent_brand_keeps_its_list(self):
        self.assertEqual(self.names(), ["Opus 9"])
        self.assertEqual(self.names(), ["Opus 9"], "not asked again at once")
        self.host.MODELS_FRESH = 0
        self.answers = [[{"id": "opus", "label": "Opus 9.1"}], [], []]
        self.assertEqual(self.names(), ["Opus 9.1"])
        self.assertEqual(self.names(), ["Opus 9.1"])

    def test_the_names_in_the_file_show_until_a_brand_answers(self):
        self.answers = [[]]
        self.assertEqual(self.names(), ["Fable", "Opus", "Sonnet", "Haiku"])


class Effort(HostCase):
    """The owner sets how hard an agent thinks; every session and turn after that is started with it."""

    def setUp(self):
        super().setUp()
        levels = lambda *names: [{"id": n} for n in names]
        self.host.brand_models = {"codex": [{"id": "big", "label": "Big", "efforts": levels("low", "high", "ultra")},
                                            {"id": "small", "label": "Small", "efforts": levels("low", "high")}]}
        self.studio.register("agt_lead", name="Lead", role="pm", world="portfolio", provider="codex", session="s")
        self.studio.update("agt_lead", stopped=True)

    def test_it_must_be_a_level_the_model_takes(self):
        for model, level in (("small", "ultra"), (None, "ultra"), ("unknown", "low"), ("big", ["low"])):
            with self.assertRaisesRegex(studio_base.ToolError, "does not offer"):
                self.host.robin_seat({"agent": "agt_lead", "provider": "codex", "model": model, "effort": level})
        self.assertEqual(self.host.robin_seat({"agent": "agt_lead", "provider": "codex", "effort": "high"})["effort"], "high",
                         "a brand that chooses the model takes what all its models take")
        self.assertIsNone(self.host.robin_seat({"agent": "agt_lead", "provider": "codex", "model": "big"})["effort"], "left out, it is the brand's own default")

    def test_a_woken_agent_starts_with_it_and_keeps_it_for_every_turn(self):
        self.host.robin_seat({"agent": "agt_lead", "provider": "codex", "model": "big", "effort": "ultra"})
        self.host._wake("agt_lead", self.studio.agent("agt_lead")["gen"])
        agent = self.studio.agent("agt_lead")
        self.assertEqual((agent["model"], agent["effort"], agent["stopped"] if "stopped" in agent else False), ("big", "ultra", False))
        self.assertEqual(agent["flags"][-2:], ["-c", 'model_reasoning_effort="ultra"'])
        self.assertEqual(self.codex.specs[-1].flags[-2:], agent["flags"][-2:])
        self.assertEqual(launch.refresh(self.studio, agent, vault=self.vault, state_root=self.host.state_root, host_url=self.host.url)["flags"][-1],
                         'model_reasoning_effort="ultra"', "also after its access is rebuilt")

    def test_each_brand_is_told_in_its_own_way(self):
        self.assertEqual(launch.effort_flags("claude", "max"), ["--effort", "max"])
        self.assertEqual([launch.effort_flags(b, "max") for b in ("hermes", "gemini", "hermes-hotaru")], [[], [], []])
        self.assertEqual(launch.effort_flags("claude", None), [])


if __name__ == "__main__":
    unittest.main()
