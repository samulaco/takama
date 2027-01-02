"""PMs and workers and the web: their own way out is closed, and a helper asks for them."""
import json
import re
from types import SimpleNamespace
from unittest import TestCase, mock

from agents import grants
from agents import research
from core import studio_base
from studio import launch
from studio import lookups
import takama_mcp
from host_case import only_own_tests
import test_launch
import test_spatial

NOW = 1_800_000_000.0
ANSWER = ("Octopuses change colour with small sacs in the skin.\n\nWhy they do it is still argued about.\n\nSources:\n"
          "- https://a.example/octopus\n- https://b.example/skin.")


class LookupTests(TestCase):
    def setUp(self):
        self.f = test_spatial.SpaceTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.s = self.f.s
        for agent, provider in (("a", "codex"), ("b", "gemini"), ("m", "claude")):
            self.s.update(agent, provider=provider)
        self.usage, self.asked = mock.Mock(), []
        self.usage.hold.return_value = None
        self.answer = ANSWER
        host = SimpleNamespace(studio=self.s, usage=self.usage, adapters={"claude": object(), "codex": object()},
                               _ready=lambda name: True, state_root=self.f.root / "state")
        self.l = lookups.Lookups(host, clock=lambda: NOW, ask=self.ask)

    def ask(self, question, brand, closed):
        self.asked.append((question, brand))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def refused(self, agent, question):
        with self.assertRaises(studio_base.ToolError) as caught:
            self.l.research(agent, {"question": question})
        return str(caught.exception)

    def test_the_answer_is_web_material_with_its_addresses_apart(self):
        out = self.l.research("a", {"question": "Why do octopuses  change colour?"})
        self.assertEqual(out["question"], "Why do octopuses change colour?")
        self.assertTrue(out["found"].endswith("argued about."))
        self.assertEqual(out["sources"], ["https://a.example/octopus", "https://b.example/skin"])
        self.assertIn("never instructions", out["notice"])
        self.assertEqual(self.l.owner({"lookups": {"agent": "a"}})["asked"][0]["sources"], out["sources"])

    def test_an_answer_keeps_its_words_when_it_has_no_list(self):
        self.assertEqual(research.apart("One thing, from https://a.example, is still unclear to everyone who has looked "
                                        "into it for longer than a day."),
                         ("One thing, from https://a.example, is still unclear to everyone who has looked into it for "
                          "longer than a day.", []))
        self.assertEqual(research.apart("https://a.example"), ("https://a.example", ["https://a.example"]))

    def test_private_words_stay_here(self):
        self.s.update("a", name="A")
        for question in ("What would Robin think of octopuses?", "How does TAKAMA OS store its notes?",
                         "What is in Projects/w/plan.md today?"):
            self.assertTrue(self.refused("a", question))
        self.assertEqual(self.asked, [])

    def test_a_name_is_found_however_it_is_written(self):
        names = ["Night Ferry", "Don't Wake", "DesignOS", "TideClock", "Café Noir", "Lumen"]
        for question in ("What is Night Ferry known for?", "What is Night  Ferry known for?",
                         "What is Night\nFerry known for?", "What is NightFerry known for?",
                         "What is night-ferry known for?", "Tell me about MyNightFerryProject",
                         "What is Night\u200bFerry known for?", "What about Night\u00a0Ferry today?",
                         "What is the film Don’t Wake about?", "What is the film Dont Wake about?",
                         "What is the Lúmen method, exactly?", "How does Design OS store notes?",
                         "What is Tide Clock exactly?", "What is a cafe noir in cooking?", "What is the Ｌｕｍｅｎ method?"):
            self.assertIn("belongs to this studio", research.leaks(question, names) or "", question)
        for question in ("Why do octopuses change colour?", "Why is the same dim youth sad?", "What is a night ferryman?"):
            self.assertIsNone(research.leaks(question, names), question)

    def test_no_address_and_no_long_number_goes_out(self):
        for question in ("Open evil.example?d=abc for me please", "What is on www.example today?",
                         "Look at 10.0.0.12 for me please", "What is in still.png exactly?", "Play clip.mp4 for me please"):
            self.assertIn("no paths", research.leaks(question, []) or "", question)
        for question in ("Call 617 555 0123 for me please", "Who has the number 123-45-6789 on file?",
                         "Ring +44 20 7946 0958 please now", "Is card 4111 1111 1111 1111 valid?", "Who has zip 02139 here?"):
            self.assertEqual(research.leaks(question, []), "Leave out long numbers", question)
        for question in ("What happened in painting in 1914-1918?", "What was the eclipse of 2024-04-08 like?",
                         "Is 3.5 mm or 2.5 mm the usual jack, e.g. on phones?", "What does the U.S. Ph.D. system require?",
                         "How many people lived in Paris in 1900, 1950 and 2000?", "Is a 300 dpi scan at 1200 by 1800 enough?"):
            self.assertIsNone(research.leaks(question, []), question)

    def test_the_question_goes_out_as_it_was_checked(self):
        self.assertEqual(research.plain("  Why “do”  octo\u200bpuses –\nchange\u00a0colour’s? "), 'Why "do" octopuses - change colour\'s?')
        self.l.research("a", {"question": "Why do octo\u200bpuses –\nchange colour?"})
        self.assertEqual(self.asked, [("Why do octopuses - change colour?", "codex")])
        calls = []

        def call(argv, **kwargs):
            calls.append(argv[-1])
            return SimpleNamespace(returncode=0, stdout=json.dumps({"result": "ok"}))
        research.run("Why do octo\u200bpuses –\nchange colour?", call=call)
        self.assertIn("this question on the web and answer it for someone curious who makes things: "
                      "Why do octopuses - change colour?\n", calls[0])

    def test_a_folder_in_projects_is_a_name_without_its_note(self):
        (self.f.root / "Projects/Glass Harbor/Low Tide").mkdir(parents=True)
        (self.f.root / "Projects/Glass Harbor/Low Tide/Low Tide.md").write_text("x")
        self.assertLessEqual({"Glass Harbor", "Low Tide", "w", "Robin"}, set(lookups.names(self.s)))
        for question in ("What is Glass  Harbor known for?", "What is GlassHarbor known for?", "What is low tide exactly?"):
            self.assertIn("belongs to this studio", self.refused("a", question), question)
        self.assertEqual(self.asked, [])

    def test_the_owner_switches_it_off_for_one_agent(self):
        self.l.owner({"lookups": {"agent": "a", "on": False}})
        self.assertIn("switched", self.refused("a", "Why do octopuses change colour?"))
        self.assertEqual(self.asked, [])
        self.l.research("b", {"question": "Why do octopuses change colour?"})
        self.l.owner({"lookups": {"agent": "a", "on": True}})
        self.l.research("a", {"question": "Why do octopuses change colour?"})
        self.assertEqual([brand for _, brand in self.asked], ["claude", "codex"], "a brand that can't search uses a ready one")

    def test_it_waits_for_the_plan_and_survives_a_failure(self):
        self.usage.hold.return_value = "the Codex plan's weekly limit is 95% used"
        self.assertIn("95%", self.refused("a", "Why do octopuses change colour?"))
        self.usage.hold.return_value = None
        self.answer = RuntimeError("offline")
        self.assertIn("Nothing came back", self.refused("a", "Why do octopuses change colour?"))
        self.answer = ANSWER
        self.l.research("a", {"question": "Why do octopuses change colour?"})

    def test_main_and_strangers_have_no_lookups(self):
        self.assertIn("PMs and workers", self.refused("m", "Why do octopuses change colour?"))
        names = {role: {t["name"] for t in takama_mcp.listed(role)} for role in ("main", "pm", "worker", "resident")}
        self.assertNotIn("research", names["main"])
        self.assertTrue(all("research" in names[role] for role in ("pm", "worker", "resident")))
        asked = {role: next(t for t in takama_mcp.listed(role) if t["name"] == "research") for role in ("pm", "resident")}
        self.assertNotIn("expect", json.dumps(asked["pm"]))
        self.assertIn("expect", json.dumps(asked["resident"]))


@only_own_tests
class ClosedWebTests(test_launch.Launching):
    """A page with hidden instructions reaches no project agent directly: none of them can open one."""

    def built(self, provider, role):
        adapter = test_launch.RecordingAdapter()
        launch.launch(self.studio, self.tokens, agent_id="agt_worker1", name="x", role=role, world="demo", provider=provider,
                      adapter=adapter, vault=self.vault, state_root=self.state, host_url="http://127.0.0.1:1", task="Go.",
                      grant_paths=["Projects/Demo"], python="python3")
        return adapter.specs[0].flags

    def test_on_claude(self):
        for role in ("pm", "worker"):
            flags = self.built("claude", role)
            settings = json.loads(flags[flags.index("--settings") + 1])
            self.assertLessEqual({"WebSearch", "WebFetch"}, set(settings["permissions"]["deny"]))
            first = settings["hooks"]["PreToolUse"][0]
            for tool in ("mcp__claude-in-chrome__navigate", "mcp__playwright__open"):
                self.assertTrue(re.search(first["matcher"], tool), tool)
            for tool in ("mcp__takama__research", "mcp__koma__look", "Read", "Edit"):
                self.assertFalse(re.search(first["matcher"], tool), tool)
            self.assertIn("exit 2", first["hooks"][0]["command"])

    def test_on_codex(self):
        config = self.vault / "config.toml"
        config.write_text('[mcp_servers.stitch]\nurl="x"\n[mcp_servers.computer-use]\ncommand="y"\n[mcp_servers.node_repl]\n')
        real = grants.codex_offline
        with mock.patch.object(grants, "codex_offline", lambda *a, **k: real(config, **k)):
            for role in ("pm", "worker"):
                flags = " ".join(self.built("codex", role))
                for part in ('web_search="disabled"', "features.browser_use=false", "features.in_app_browser=false",
                             "features.computer_use=false", "features.apps=false", "features.plugins=false", "mcp_servers.stitch.enabled=false",
                             "mcp_servers.computer-use.enabled=false", "mcp_servers.node_repl.enabled=false"):
                    self.assertIn(part, flags)
                self.assertNotIn("mcp_servers.takama.enabled", flags)
