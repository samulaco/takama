"""What an agent sees of TAKAMA's tools when its session begins: a small core, and a map of the rest."""
from unittest import TestCase, mock

import takama_mcp as mcp
from host_case import only_own_tests
import test_launch

ROLES = ("main", "pm", "worker", "resident")


class ToolMapTests(TestCase):
    def start(self, role, client="claude-code"):
        with mock.patch.object(mcp, "ACCESS", {"role": role}), mock.patch.object(mcp, "CLIENT", {"name": ""}):
            said = mcp.handle({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": client}}})["result"].get("instructions", "")
            return said, mcp.handle({"id": 2, "method": "tools/list"})["result"]["tools"]

    def test_every_tool_is_on_the_map_and_the_map_names_no_other(self):
        named = [n for _, names in mcp.MAP for n in names]
        self.assertEqual(set(named), {t["name"] for t in mcp.TOOLS}, "a new tool needs a place on the map")

    def names(self, said):
        return {n.strip(" .") for line in said.split("\n- ")[1:] for n in line.split(": ", 1)[1].split(",")}

    def test_each_role_reads_only_about_tools_it_may_use(self):
        for role in ROLES:
            said, tools = self.start(role)
            have = {t["name"] for t in tools}
            refused = (set() if role == "main" else set(mcp.MAIN_ONLY)) | {n for n, who in mcp.LEADS_ONLY.items() if role not in who}
            self.assertEqual(self.names(said), have - refused, role)
        self.assertNotIn("assign", self.names(self.start("worker")[0]))

    def test_the_map_fits_what_the_brands_show(self):
        for role in ROLES:
            self.assertLess(len(mcp.CHANNEL_INSTRUCTIONS) + len(self.start(role)[0]), 4096, role)
            on_codex, _ = self.start(role, "codex-mcp-client")
            self.assertLessEqual(len(on_codex), mcp.SUMMARY, "Codex shows no more than this")
            for name in mcp.CORE[role]:
                self.assertIn(name, on_codex)

    def test_the_core_is_small_and_marked_for_claude_alone(self):
        for role in ROLES:
            marked = {t["name"] for t in self.start(role)[1] if (t.get("_meta") or {}).get("anthropic/alwaysLoad")}
            self.assertEqual(marked, set(mcp.CORE[role]), role)
            self.assertLessEqual(len(marked), 5)
            self.assertFalse([t for t in self.start(role, "codex-mcp-client")[1] if "_meta" in t])
        self.assertFalse([t for t in mcp.TOOLS if "_meta" in t], "the shared list is never changed")

    def test_nobody_lost_a_tool(self):
        self.assertEqual([len(self.start(r)[1]) for r in ROLES], [41, 47, 40, 20])

    def test_a_channel_keeps_its_own_words_first(self):
        with mock.patch.object(mcp, "CHANNEL", {"on": True, "started": False}):
            said, _ = self.start("pm")
        self.assertTrue(said.startswith(mcp.CHANNEL_INSTRUCTIONS))
        self.assertIn(mcp.MAP_INTRO, said)


@only_own_tests
class BriefTests(test_launch.Launching):
    def test_the_brief_carries_the_map_where_the_brand_does_not_show_it(self):
        said = {}
        for brand in ("codex", "claude"):
            adapter = test_launch.RecordingAdapter()
            self.go(brand, adapter)
            said[brand] = mcp.MAP_INTRO in adapter.specs[0].prompt
        self.assertEqual(said, {"codex": True, "claude": False})
