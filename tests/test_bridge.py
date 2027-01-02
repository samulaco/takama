"""The shared tools as a live agent reaches them: its own bridge process, over HTTP, with its own token."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import TestCase

from tables import commons
import test_spatial

fixtures = test_spatial.fixtures


class BridgeTests(TestCase):
    def setUp(self):
        self.f = fixtures.RobinApiTests()
        self.f.setUp()
        self.addCleanup(self.f.tearDown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        access = Path(folder.name) / "access.json"
        access.write_text(json.dumps({"url": self.f.url, "token": self.f.tokens.issue(fixtures.WORKER), "role": "worker"}))
        env = {k: v for k, v in os.environ.items() if not k.startswith("TAKAMA_")}
        self.bridge = subprocess.Popen([sys.executable, str(Path(__file__).resolve().parents[1] / "takama_mcp.py"), "--access", str(access)],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
        self.addCleanup(self._stop)
        self.n = 0

    def _stop(self):
        self.bridge.stdin.close()
        self.bridge.wait(timeout=10)
        self.bridge.stdout.close()

    def ask(self, method, **params):
        self.n += 1
        self.bridge.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}) + "\n")
        self.bridge.stdin.flush()
        answer = json.loads(self.bridge.stdout.readline())
        self.assertEqual(answer["id"], self.n)
        return answer["result"]

    def call(self, name, fails=False, **args):
        result = self.ask("tools/call", name=name, arguments=args)
        text = result["content"][0]["text"]
        self.assertEqual(result["isError"], fails, text)
        return text if fails else json.loads(text)

    def test_an_agent_works_with_others_through_its_bridge(self):
        self.ask("initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "t", "version": "1"})
        tools = {t["name"]: t for t in self.ask("tools/list")["tools"]}
        for name in ("commons", "agreements", "overview", "viewpoint", "read_space", "edit_space"):
            self.assertEqual(tools[name]["inputSchema"]["type"], "object")
            self.assertTrue(tools[name]["description"])

        self.call("viewpoint", action="hold", text="Dark is distance", why="Every lamp I removed made it larger")
        seen = self.call("read_space")
        self.assertEqual(seen["your_views"][0]["text"], "Dark is distance")
        self.call("agreements", action="suggest", text="One lamp in every shot", why="It keeps the distance")
        self.call("overview", action="arrange", note="From the dusk take",
                  ops=[{"op": "mood", "sky": ["#d98a4e"], "light": "right"}, {"op": "add", "kind": "words", "text": "One crossing"}])

        self.assertIn("closed", self.call("commons", fails=True, action="look"))
        owner = lambda act: self.f.robin("/api/owner/explore", {"commons": act})
        self.assertEqual(owner({"open": True})[0], 200)
        piece = owner({"share": {"title": "One light", "text": "Is one enough?"}})[2]["pieces"][0]["id"]
        self.call("commons", action="reply", piece=piece, stance="differs", text="It needs the rope too")
        reply = self.f.host.studio.store.tables["commons_pieces"][piece]["replies"][0]
        self.assertEqual((reply["by"], reply["stance"]), (fixtures.WORKER, "differs"))
        self.assertEqual(len(commons.open_differences(self.f.host.studio.store.tables["commons_pieces"][piece])), 1)
