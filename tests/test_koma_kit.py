"""Koma's film tools for a worker seat, on the owner's say only."""
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from work import koma_kit
from studio import launch
from agents import read_scope
from studio import studio as studio_mod
from core import write_scope
from host_case import HostCase
from sandbox_case import codex_profile
from agents import provider_registry


class KomaKitTests(HostCase):
    def make_vault(self):
        super().make_vault()
        (self.vault / "Projects" / "Koma" / "studio" / "bin").mkdir(parents=True)
        (self.vault / "Projects" / "Koma" / "studio" / "bin" / "koma.ts").write_text("// stub\n")

    def add_seats(self):
        super().add_seats()
        self.studio.register("agt_pm", name="PM", role="pm", world="portfolio", provider="codex", session="p",
                             parent="agt_main")
        self.studio.update("agt_pm", grant=["Projects/Portfolio"])

    def propose_worker(self, **over):
        args = {"role": "worker", "name": "Cutter", "provider": "codex", "task": "Cut the takes."}
        args.update(over)
        return self.host.call_tool("agt_pm", "propose_agent", args)

    def build(self, provider="codex", role="worker", koma=True, grant=("Projects/Portfolio/Exploration/Cutter",)):
        folder = self.vault / grant[0]
        folder.mkdir(parents=True, exist_ok=True)
        scope = write_scope.for_grant(self.vault, list(grant), host=launch.ROOT)
        sight = read_scope.for_agent(self.vault, role, self.vault / "Projects" / "Portfolio")
        return launch.build(provider, agent_id="agt_w", state_root=self.root / "state-root", vault=str(self.vault),
                            host_url="http://127.0.0.1:1", token="t", scope=scope, sight=sight, role=role, koma=koma)

    # -- off by default ----------------------------------------------------------------------------

    def test_a_worker_has_no_koma_server_by_default(self):
        flags, _ = self.build(koma=False)
        self.assertFalse([f for f in flags if "mcp_servers.koma" in f])
        flags, _ = self.build(provider="claude", koma=False)
        config = json.loads(Path(flags[flags.index("--mcp-config") + 1]).read_text())
        self.assertEqual(list(config["mcpServers"]), ["takama"])
        self.assertNotIn("mcp__koma", flags[flags.index("--settings") + 1])

    def test_the_roster_lists_the_kit_for_claude_and_codex_only(self):
        entries = provider_registry.registry()
        self.assertIn("koma", entries["claude"]["kits"])
        self.assertIn("koma", entries["codex"]["kits"])
        self.assertNotIn("koma", entries["hermes"]["kits"])

    # -- a request needs approval ------------------------------------------------------------------

    def test_a_pms_request_for_koma_waits_on_robins_card_where_a_plain_worker_starts(self):
        plain = self.propose_worker(name="Plain")
        self.assertEqual(plain["status"], "launching")
        self.assertEqual(plain["no_card"], "worker_under_pm")
        asked = self.propose_worker(koma=True)
        self.assertEqual(asked["status"], "proposed")
        self.assertNotIn("no_card", asked)
        request = self.host.launches.get(asked["request"])["request"]
        self.assertTrue(request["koma_requested"])
        self.assertNotIn("koma", request, "a request is not Robin's tick")
        card = self.host.launches.view()[0]
        self.assertTrue(card["koma_requested"])

    def test_koma_cannot_be_requested_for_a_pm_or_hermes(self):
        with self.assertRaises(studio_mod.ToolError):
            self.host.call_tool("agt_main", "propose_agent", {"role": "pm", "name": "P2", "world": "portfolio",
                                                              "provider": "codex", "task": "x", "koma": True})
        with self.assertRaises(studio_mod.ToolError):
            self.propose_worker(provider="hermes", koma=True)

    # -- the owner's approval ----------------------------------------------------------------------

    def approve_with_koma(self, **over):
        asked = self.propose_worker(koma=True, **over)
        record = self.host.launches.revise(asked["request"], 1, {"koma": True})
        self.assertTrue(record["request"]["koma"])
        approved, first = self.host.launches.begin_approval(asked["request"], record["revision"])
        self.assertTrue(first)
        self.host._run_launch(approved)
        return approved

    def test_robins_ticked_card_adds_koma_with_its_confinement(self):
        approved = self.approve_with_koma()
        agent_id = approved["agent"]
        self.assertTrue(koma_kit.state(self.studio, agent_id))
        flags = self.studio.agent(agent_id)["flags"]
        joined = "\n".join(flags)
        self.assertIn('mcp_servers.koma.command="/usr/bin/sandbox-exec"', joined)
        args = json.loads(next(f for f in flags if f.startswith("mcp_servers.koma.args="))[len("mcp_servers.koma.args="):])
        self.assertEqual(args[0], "-f")
        self.assertTrue(args[1].endswith("/koma.sb") and args[-2].endswith("Projects/Koma/studio/bin/koma.ts"))
        self.assertEqual(args[-1], "mcp")
        env = next(f for f in flags if f.startswith("mcp_servers.koma.env="))
        self.assertIn('"KOMA_HOME"="' + koma_kit.home_dir() + '"', env)
        self.assertIn("koma-tmp", env)
        self.assertIn("mcp_servers.koma.tool_timeout_sec=" + str(koma_kit.TOOL_TIMEOUT), joined)
        text = Path(args[1]).read_text()
        self.assertIn("(deny network*)", text)
        self.assertIn("Exploration/Cutter", text)
        self.assertIn(koma_kit.home_dir() + "/engine", text)
        self.assertEqual(oct(Path(args[1]).stat().st_mode & 0o777), "0o600")
        self.assertIn("Koma's film tools are on", self.codex.specs[-1].prompt)

    def test_a_claude_worker_gets_the_server_in_its_mcp_file(self):
        flags, _ = self.build(provider="claude")
        config = json.loads(Path(flags[flags.index("--mcp-config") + 1]).read_text())
        self.assertEqual(set(config["mcpServers"]), {"takama", "koma"})
        koma = config["mcpServers"]["koma"]
        self.assertEqual(koma["command"], "/usr/bin/sandbox-exec")
        self.assertEqual(koma["env"]["KOMA_HOME"], koma_kit.home_dir())
        self.assertTrue(koma["env"]["TMPDIR"].endswith("koma-tmp"))
        self.assertIn("mcp__koma", flags[flags.index("--settings") + 1])

    def test_on_codex_the_server_keeps_the_folders_its_own_sandbox_opens(self):
        made = {"command": "/usr/bin/sandbox-exec", "args": [], "env": {}}
        with mock.patch.object(koma_kit, "server", return_value=made) as server:
            flags, _ = self.build()
        self.assertIn("mcp_servers.koma.enabled=true", flags, "also when the owner's own server of that name is closed")
        home = os.path.realpath(Path.home())
        self.assertEqual(codex_profile(flags)[1][home], "deny", "the seat's own shell")
        self.assertNotIn(home, server.call_args.kwargs["closed"], "Koma's profile closes it and reopens what node needs")

    def test_a_charter_start_never_carries_it_even_if_the_flag_is_set(self):
        asked = self.propose_worker(koma=True)
        record = self.host.launches.revise(asked["request"], 1, {"koma": True})
        self.assertIsNone(self.host.charter.launch_rule(self.studio, record["request"], self.studio.agent("agt_pm")))
        charter_made = {**record, "agent": "agt_x", "approved_by": "charter:worker_under_pm"}
        self.assertFalse(koma_kit.from_card(record["request"], charter_made))

    # -- refusals ----------------------------------------------------------------------------------

    def test_build_refuses_main_a_pm_hermes_and_a_seat_without_a_folder(self):
        with self.assertRaises(ValueError):
            self.build(role="pm")
        with self.assertRaises(ValueError):
            self.build(role="main")
        with self.assertRaises(ValueError):
            self.build(provider="hermes")
        with self.assertRaises(ValueError):
            koma_kit.server(self.root / "ad", vault=self.vault, scope=None)

    def test_seat_koma_is_robins_and_only_for_a_worker_that_can_carry_it(self):
        self.studio.register("agt_w", name="W", role="worker", world="portfolio", provider="codex", parent="agt_pm")
        self.studio.update("agt_w", grant=["Projects/Portfolio/Exploration/W"])
        with self.assertRaises(studio_mod.ToolError):
            koma_kit.set_seat(self.studio, "agt_w", True, by="agt_pm")
        self.assertFalse(koma_kit.state(self.studio, "agt_w"))
        for agent in ("agt_main", "agt_pm", "nobody"):
            with self.assertRaises(studio_mod.ToolError):
                koma_kit.set_seat(self.studio, agent, True)
        self.studio.register("agt_h", name="H", role="worker", world="portfolio", provider="hermes", parent="agt_pm")
        self.studio.update("agt_h", grant=["Projects/Portfolio/Exploration/H"])
        with self.assertRaises(studio_mod.ToolError):
            koma_kit.set_seat(self.studio, "agt_h", True)
        self.assertEqual(koma_kit.set_seat(self.studio, "agt_w", True)["koma"], True)
        self.assertTrue(koma_kit.state(self.studio, "agt_w"))
        self.assertFalse(koma_kit.state(self.studio, "agt_h"))
        koma_kit.set_seat(self.studio, "agt_w", False)
        self.assertFalse(koma_kit.state(self.studio, "agt_w"))

    def test_turning_it_off_beats_the_card_and_a_brand_change_drops_it(self):
        approved = self.approve_with_koma()
        agent_id = approved["agent"]
        koma_kit.set_seat(self.studio, agent_id, False)
        self.assertFalse(koma_kit.state(self.studio, agent_id))
        koma_kit.set_seat(self.studio, agent_id, True)
        self.studio.update(agent_id, provider="hermes")
        self.assertFalse(koma_kit.state(self.studio, agent_id))

    # -- the real sandbox --------------------------------------------------------------------------

    @unittest.skipUnless(os.path.exists(koma_kit.SANDBOX_EXEC) and shutil.which("node"), "needs sandbox-exec and node")
    def test_the_profile_confines_writes_and_reads(self):
        grant = "Projects/Portfolio/Exploration/Cutter"
        folder = self.vault / grant
        folder.mkdir(parents=True)
        (self.vault / "Projects" / "Portfolio" / "Other").mkdir()
        (self.vault / "Projects" / "Portfolio" / "Other" / "secret.txt").write_text("no")
        (folder / "mine.txt").write_text("yes")
        home = self.root / "komahome"
        (home / "engine").mkdir(parents=True)
        tmp = self.root / "ktmp"
        tmp.mkdir()
        scope = write_scope.for_grant(self.vault, [grant], host=launch.ROOT)
        real = Path(os.path.realpath(self.vault))
        text = koma_kit.profile(scope, studio=real / "Projects" / "Koma" / "studio", tmp_dir=os.path.realpath(tmp),
                                home=os.path.expanduser("~"), koma_home=os.path.realpath(home), tool_dirs=[],
                                closed=[str(real)], own=[str(real / grant)])
        sb = self.root / "k.sb"
        sb.write_text(text)

        def run(*argv):
            return subprocess.run([koma_kit.SANDBOX_EXEC, "-f", str(sb), *argv], capture_output=True, text=True).returncode

        self.assertEqual(run("/usr/bin/touch", str(folder / "new.mp4")), 0)
        self.assertEqual(run("/usr/bin/touch", str(tmp / "scratch")), 0)
        self.assertEqual(run("/usr/bin/touch", str(home / "films.json")), 0)
        self.assertNotEqual(run("/usr/bin/touch", str(home / "engine" / "swapped")), 0, "the engine build is read-only")
        self.assertNotEqual(run("/usr/bin/touch", str(real / "Projects" / "Portfolio" / "Other" / "x")), 0)
        self.assertNotEqual(run("/usr/bin/touch", str(self.root / "outside.txt")), 0)
        self.assertEqual(run("/bin/cat", str(folder / "mine.txt")), 0)
        self.assertNotEqual(run("/bin/cat", str(real / "Projects" / "Portfolio" / "Other" / "secret.txt")), 0)


if __name__ == "__main__":
    unittest.main()
