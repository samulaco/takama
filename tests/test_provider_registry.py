"""The provider/model registry, the per-agent Hermes profile, and a Hermes launch build."""
import contextlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from studio import launch
from agents import provider_registry
from agents import providers
from core import write_scope


@contextlib.contextmanager
def gemini_switched_on():
    """The registry as if providers.json said ``"enabled": true`` for Gemini: for the tests that
    exercise Gemini's code while the shipped file keeps it off. Also usable as a decorator."""
    key = str(provider_registry.ROOT / "providers.json")
    saved = provider_registry._cache.pop(key, None)
    with tempfile.TemporaryDirectory() as tmp:
        data = json.loads(Path(key).read_text(encoding="utf-8"))
        data["gemini"]["enabled"] = True
        copy = Path(tmp) / "providers.json"
        copy.write_text(json.dumps(data))
        provider_registry._cache[key] = provider_registry._load(copy)
        try:
            yield
        finally:
            provider_registry._cache.pop(key, None)
            if saved is not None:
                provider_registry._cache[key] = saved


class Registry(unittest.TestCase):
    def test_the_switched_on_brands_are_listed_with_their_models(self):
        listing = {p["id"]: p for p in provider_registry.describe()["providers"]}
        self.assertEqual(set(listing), {"claude", "codex", "hermes", "hermes-hotaru"})
        self.assertEqual([m["id"] for m in listing["claude"]["models"]], ["fable", "opus", "sonnet", "haiku"])

    def test_gemini_is_off_by_one_line_and_switching_it_on_brings_it_back(self):
        self.assertEqual(provider_registry.disabled(), ("gemini",))
        self.assertNotIn("gemini", provider_registry.names())
        with self.assertRaises(provider_registry.UnknownProvider):
            provider_registry.require("gemini")
        with tempfile.TemporaryDirectory() as tmp:
            data = json.loads((provider_registry.ROOT / "providers.json").read_text(encoding="utf-8"))
            self.assertIs(data["gemini"]["enabled"], False)
            data["gemini"]["enabled"] = True
            path = Path(tmp) / "providers.json"
            path.write_text(json.dumps(data))
            self.assertIn("gemini", provider_registry.names(path))
            self.assertEqual(provider_registry.disabled(path), ())
            self.assertEqual(provider_registry.require("gemini", path)["roles"], ["worker"])
            self.assertEqual(provider_registry.names(path), ("claude", "codex", "gemini", "hermes", "hermes-hotaru"))
        self.assertEqual(provider_registry.names(), ("claude", "codex", "hermes", "hermes-hotaru"))

    def test_the_brand_made_for_hotaru_is_offered_to_nobody_else(self):
        self.assertEqual(provider_registry.crew(), ("claude", "codex", "hermes"))
        self.assertNotIn("hermes-hotaru", provider_registry.leads())
        self.assertEqual(provider_registry.explorers(), ("claude", "codex", "hermes-hotaru"))
        self.assertTrue(provider_registry.only_explorer("hermes-hotaru"))
        self.assertFalse(provider_registry.only_explorer("claude"))
        entry = provider_registry.require("hermes-hotaru")
        self.assertEqual(entry["cost"], "pay-per-use")
        self.assertIn("DeepSeek", entry["note"], "the owner reads who gets his folder before choosing")

    def test_the_roster_records_strengths_cost_and_kits(self):
        listing = {p["id"]: p for p in provider_registry.describe()["providers"]}
        self.assertEqual(listing["hermes"]["cost"], "pay-per-use")
        self.assertEqual({listing[n]["cost"] for n in ("claude", "codex")}, {"included"})
        self.assertIn("codex-images", listing["codex"]["kits"])
        self.assertTrue(all(listing[n]["strengths"] for n in listing))

    def test_a_cost_outside_the_two_kinds_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "providers.json"
            path.write_text(json.dumps({"x": {"cost": "free"}}))
            with self.assertRaises(ValueError):
                provider_registry.registry(path)

    def test_only_installed_providers_are_offered(self):
        listing = provider_registry.describe(available={"claude": 1, "hermes": 1})["providers"]
        self.assertEqual([p["id"] for p in listing], ["claude", "hermes"])

    def test_any_model_name_is_accepted_but_never_a_flag(self):
        for model in ("opus", "claude-opus-5-5", "gpt-5.5", "anthropic/claude-sonnet-4.6", "deepseek-flash", "o3-mini"):
            self.assertTrue(provider_registry.valid_model(model), model)
        for model in ("-rf", "--model", "", "a b", "x;y", "a" * 61, None, 5):
            self.assertFalse(provider_registry.valid_model(model), model)

    def test_a_new_provider_or_model_is_a_data_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "providers.json"
            path.write_text(json.dumps({"claude": {"label": "C", "models": [{"id": "claude-next"}]},
                                        "newcli": {"label": "New"}}))
            self.assertEqual(provider_registry.names(path), ("claude", "newcli"))
            self.assertEqual(provider_registry.registry(path)["claude"]["models"][0]["label"], "claude-next")
            path.write_text(json.dumps({"claude": {"models": [{"id": "--bad"}]}}))
            provider_registry._cache.pop(str(path), None)
            with self.assertRaises(ValueError):
                provider_registry.registry(path)

    def test_unknown_provider_is_named_in_the_error(self):
        with self.assertRaises(provider_registry.UnknownProvider) as ctx:
            provider_registry.require("nonesuch")
        self.assertIn("claude", str(ctx.exception))


class HermesLaunch(unittest.TestCase):
    def test_build_gives_a_toolless_seat_only_its_query_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = os.path.realpath(tmp)
            vault, state = Path(tmp) / "vault", Path(tmp) / "state"
            (vault / "Projects/Demo").mkdir(parents=True)
            home = Path(tmp) / "hh"
            os.environ["TAKAMA_HERMES_HOME"] = str(home)
            self.addCleanup(os.environ.pop, "TAKAMA_HERMES_HOME", None)
            scope = write_scope.for_grant(vault, ["Projects/Demo"], host=Path(tmp) / "host")
            flags, cwd = launch.build("hermes", agent_id="agt_h1", state_root=state, vault=vault,
                                      host_url="http://127.0.0.1:1", token="t", scope=scope)
            self.assertEqual(flags, ["--takama-queries", str(state / "agents" / "agt_h1" / "queries")])
            self.assertEqual(providers.HermesCLI.queries_folder(flags), flags[1])
            self.assertTrue(Path(flags[1]).is_dir())
            self.assertFalse(home.exists(), "nothing written under the Hermes home")
            self.assertFalse((state / "agents" / "agt_h1" / "hermes.sb").exists())
            self.assertEqual(Path(cwd).parent.name, "work")


if __name__ == "__main__":
    unittest.main()
