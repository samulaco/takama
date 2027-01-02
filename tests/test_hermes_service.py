"""The settings of the paid service behind Hermes: what is read, what is refused, and that every part follows them."""
import copy
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agents import hermes_service
from agents import provider_registry
from core.paths import ROOT

FILE = json.loads((ROOT / "providers.json").read_text(encoding="utf-8"))
OTHER = {"name": "Moonshot", "provider": "kimi-coding", "url": "https://api.moonshot.ai/v1/", "key_name": "KIMI_API_KEY",
         "url_name": "KIMI_BASE_URL", "profile": "mine"}
KIMI = {"id": "kimi-k9", "label": "Kimi K9", "price": {"input": 1, "cached": 0.1, "output": 3}}


class Settings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "providers.json"

    def put(self, **entry):
        data = copy.deepcopy(FILE)
        data[hermes_service.BRAND].update(entry)
        self.path.write_text(json.dumps(data))
        provider_registry._cache.pop(str(self.path), None)
        return self.path

    def refused(self, words, **entry):
        with self.assertRaises(hermes_service.NotSet) as caught:
            hermes_service.read(self.put(**entry))
        self.assertIn(words, str(caught.exception))
        return str(caught.exception)

    def test_the_shipped_file_names_deepseek_with_a_price(self):
        service = hermes_service.read()
        self.assertEqual((service.name, service.model(), service.context()), ("DeepSeek", "deepseek-flash", 200_000))
        self.assertEqual(service.forwarded()["models"]["deepseek-flash"]["price"], {"input": .30, "cached": .006, "output": 1.20})
        self.assertIsNone(hermes_service.problem())

    def test_another_service_and_model_need_only_the_file(self):
        path = self.put(service=OTHER, default_model="kimi-k9", models=[KIMI, {"id": "kimi-free", "label": "No price"}])
        service = hermes_service.read(path)
        self.assertEqual((service.url, service.model(), service.balance), ("https://api.moonshot.ai/v1", "kimi-k9", None))
        self.assertIn("add KIMI_API_KEY to the mine profile", service.sign_in)
        with self.assertRaisesRegex(hermes_service.NotSet, "does not know the price of kimi-free"):
            service.model("kimi-free")
        entry = provider_registry.require(hermes_service.BRAND, path)
        self.assertEqual((entry["label"], [m["id"] for m in entry["models"]]), ("Hermes for Hotaru (Moonshot)", ["kimi-k9"]))
        self.assertTrue(entry["note"].endswith("Read its policy before you choose it."), "no other service's policy is shown")
        self.assertIn("Moonshot reads Hotaru's folder", entry["note"])
        self.assertNotIn("DeepSeek", entry["note"])

    def test_a_key_put_in_the_file_is_refused_and_not_repeated(self):
        said = self.refused("The key itself goes in the Hermes profile", service={**OTHER, "key_name": "sk-pretend-0123456789"})
        self.assertNotIn("pretend", said)

    def test_what_is_wrong_is_said(self):
        for url in ("http://api.moonshot.ai/v1", "https://me:word@api.moonshot.ai", "https://api.moonshot.ai/v1?key=1", "", None):
            self.refused("service.url must be a plain https address", service={**OTHER, "url": url})
        self.refused("service.profile", service={**OTHER, "profile": "../default"})
        self.refused("names no service", service=None)
        self.refused("has a price", models=[{"id": "x", "price": {"input": 1}}])
        for price in ({"input": -1, "cached": 0, "output": 1}, {"input": True, "cached": 0, "output": 1}, {"input": "1", "cached": 0, "output": 1}):
            self.refused("has a price", models=[{"id": "x", "price": price}])
        self.refused("context of kimi-k9", models=[{**KIMI, "context": 5}])
        for cheaper in ({}, {"times": 2, "except_utc": [[1, 4]]}, {"times": .5, "except_utc": [[4, 1]]}, {"times": .5}, "half"):
            self.refused("cheaper must be like", models=[{**KIMI, "cheaper": cheaper}])

    def test_a_default_without_a_price_is_a_problem_the_owner_reads(self):
        with mock.patch.dict(hermes_service._kept, {"it": hermes_service.read(self.put(default_model="kimi-k9"))}):
            self.assertIn("does not know the price of kimi-k9", hermes_service.problem())


class OnePlace(unittest.TestCase):
    def test_no_code_names_the_service_or_its_model(self):
        """The one exception is an example in the settings' own error message."""
        named = {}
        for path in [*ROOT.glob("*.py"), *(p for d in ("agents", "server", "studio", "resident", "core") for p in (ROOT / d).glob("*.py")),
                     *(ROOT / "ui").glob("*.js")]:
            for line in path.read_text(encoding="utf-8").splitlines():
                code = re.sub(r"^\s*(#|//).*|\s(#|//) .*", "", line)
                if re.search("deepseek", code, re.I):
                    named.setdefault(path.name, []).append(line.strip())
        self.assertEqual(set(named), {"hermes_service.py", "takama_forward.py"}, named)


if __name__ == "__main__":
    unittest.main()
