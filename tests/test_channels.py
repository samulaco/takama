"""TAKAMA's MCP server as a Claude Code channel (no Claude binary needed)."""
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from core import channels
from agents import delivery
import host as host_mod
from studio import launch
from agents import providers
from studio import studio as studio_mod
import takama_mcp
from core import threads
from core.coordination_store import CoordinationStore
from core.turns import TurnReceipts
from host_case import AnyHost, fake_mailroom

HERE = Path(__file__).resolve().parents[1]


class AlwaysAttached:
    def attached(self, provider, session):
        return True


class NoWake(providers.Provider):
    name = "claude"

    def status(self, session):
        return providers.Status(alive=True, busy=True)

    def deliver(self, session, notice, *, cwd, flags=()):
        raise AssertionError("a channel delivery must never stop/resume the session")


class NoticesTests(unittest.TestCase):
    def test_pending_until_acked_and_connected_while_polling(self):
        n = channels.Notices()
        self.assertFalse(n.connected("agt_a"))
        n.push("agt_a", {"id": "trn_1", "thread": "t", "count": 2})
        got = n.wait("agt_a", 0)
        self.assertEqual([x["id"] for x in got], ["trn_1"])
        self.assertTrue(n.connected("agt_a"))
        self.assertEqual(len(n.wait("agt_a", 0)), 1)
        n.ack("agt_a", ["trn_1"])
        self.assertEqual(n.wait("agt_a", 0), [])

    def test_a_long_poll_wakes_when_a_notice_arrives(self):
        n = channels.Notices()
        got = []
        t = threading.Thread(target=lambda: got.extend(n.wait("agt_a", 5)))
        t.start()
        time.sleep(0.1)
        self.assertTrue(n.connected("agt_a"))
        n.push("agt_a", {"id": "trn_2", "thread": "t", "count": 1})
        t.join(2)
        self.assertEqual([x["id"] for x in got], ["trn_2"])


class DeliveryTests(unittest.TestCase):
    def test_claude_with_a_live_channel_gets_a_push_even_while_attached_and_busy(self):
        tmp = tempfile.TemporaryDirectory()
        store = CoordinationStore(Path(tmp.name) / "s")
        d = delivery.Deliverer({"claude": NoWake()}, AlwaysAttached(), TurnReceipts(store))
        d.channels = channels.Notices()
        d.channels.wait("agt_c", 0)
        batch = [{"id": "evt_aaaa0001", "cause": "evt_aaaa0001", "hop": 0, "thread": "thr_x"}]
        out = d.deliver({"id": "agt_c", "provider": "claude", "session": "s1", "busy": True}, batch, cwd="/w")
        self.assertEqual(out.action, "turn")
        self.assertEqual(d.channels.pending("agt_c")[0]["thread"], "thr_x")
        store.close()
        tmp.cleanup()

    def test_without_a_channel_an_attached_claude_is_still_held(self):
        tmp = tempfile.TemporaryDirectory()
        store = CoordinationStore(Path(tmp.name) / "s")
        d = delivery.Deliverer({"claude": NoWake()}, AlwaysAttached(), TurnReceipts(store))
        d.channels = channels.Notices()
        batch = [{"id": "evt_aaaa0002", "cause": "evt_aaaa0002", "hop": 0, "thread": "thr_x"}]
        out = d.deliver({"id": "agt_c", "provider": "claude", "session": "s1"}, batch, cwd="/w")
        self.assertEqual(out.action, "held")
        store.close()
        tmp.cleanup()


class McpChannelTests(unittest.TestCase):
    def setUp(self):
        takama_mcp.CHANNEL.update(on=False, started=False)

    def tearDown(self):
        takama_mcp.CHANNEL.update(on=False, started=False)

    def test_initialize_declares_the_channel_only_in_channel_mode(self):
        msg = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
        self.assertNotIn("experimental", takama_mcp.handle(msg)["result"]["capabilities"])
        takama_mcp.CHANNEL["on"] = True
        result = takama_mcp.handle(msg)["result"]
        self.assertEqual(result["capabilities"]["experimental"], {"claude/channel": {}})
        self.assertIn("takama read", result["instructions"])

    def test_event_carries_ids_only_and_meta_keys_are_identifiers(self):
        event = takama_mcp.channel_event({"id": "trn_9", "thread": "thr_abc", "count": 3})
        self.assertEqual(event["method"], "notifications/claude/channel")
        self.assertTrue(all(k.isidentifier() for k in event["params"]["meta"]))
        self.assertIn("thr_abc", event["params"]["content"])

    def test_poller_pushes_then_acks(self):
        out, calls = io.StringIO(), []
        stop = threading.Event()

        def request(method, path, body=None):
            calls.append((method, path, body))
            if method == "GET":
                if len([c for c in calls if c[0] == "GET"]) > 1:
                    stop.set()
                    return {"notices": []}
                return {"notices": [{"id": "trn_1", "thread": "thr_1", "count": 1}]}
            return {"acked": 1}
        takama_mcp.poll_notices(out, request=request, stop=stop)
        lines = [json.loads(l) for l in out.getvalue().splitlines()]
        self.assertEqual(lines[0]["method"], "notifications/claude/channel")
        self.assertIn(("POST", "/api/agent/notices/ack", {"ids": ["trn_1"]}), calls)


class EndToEndTests(AnyHost):
    """The real takama_mcp.py --channel subprocess against a real host."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.store = CoordinationStore(root / "state")
        self.mail = fake_mailroom()
        deliverer = delivery.Deliverer({}, AlwaysAttached(), TurnReceipts(self.store))
        self.studio = studio_mod.Studio(self.store, threads.ThreadBook(self.store), self.mail, deliverer)
        self.studio.add_world("w", root / "W")
        self.studio.register("agt_cl", name="cl", role="pm", world="w", provider="claude", session="s1")
        self.tokens = host_mod.Tokens(self.store)
        self.host = host_mod.Host(self.studio, self.tokens)
        self.serve()
        self.access = root / "access.json"
        self.access.write_text(json.dumps({"url": self.url, "token": self.tokens.issue("agt_cl")}))

    def test_a_pushed_notice_comes_out_of_the_agents_server_as_a_channel_event(self):
        proc = subprocess.Popen([sys.executable, str(HERE / "takama_mcp.py"), "--channel", "--access", str(self.access)],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\n")
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
            proc.stdin.flush()
            init = json.loads(proc.stdout.readline())
            self.assertEqual(init["result"]["capabilities"]["experimental"], {"claude/channel": {}})
            deadline = time.monotonic() + 5
            while not self.host.notices.connected("agt_cl") and time.monotonic() < deadline:
                time.sleep(0.05)
            self.host.notices.push("agt_cl", {"id": "trn_x1", "thread": "thr_42", "count": 2})
            event = json.loads(proc.stdout.readline())
            self.assertEqual(event["method"], "notifications/claude/channel")
            self.assertEqual(event["params"]["meta"]["thread"], "thr_42")
            deadline = time.monotonic() + 5
            while self.host.notices.pending("agt_cl") and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertEqual(self.host.notices.pending("agt_cl"), [])
        finally:
            proc.kill()
            proc.wait(5)
            proc.stdin.close()
            proc.stdout.close()


class LaunchFlagTests(unittest.TestCase):
    def test_channels_are_opt_in(self):
        tmp = tempfile.TemporaryDirectory()
        saved = launch.CLAUDE_WORK_ROOT
        launch.CLAUDE_WORK_ROOT = Path(tmp.name) / "work"
        try:
            with mock.patch.dict(os.environ, {"TAKAMA_CLAUDE_CHANNELS": ""}):
                flags, _ = launch.build("claude", agent_id="agt_x", state_root=tmp.name, vault=tmp.name,
                                        host_url="http://127.0.0.1:1", token="t", scope=None)
            self.assertNotIn("--dangerously-load-development-channels", flags)
            with mock.patch.dict(os.environ, {"TAKAMA_CLAUDE_CHANNELS": "1"}):
                flags, _ = launch.build("claude", agent_id="agt_x", state_root=tmp.name, vault=tmp.name,
                                        host_url="http://127.0.0.1:1", token="t", scope=None)
            self.assertIn("server:takama", flags)
            mcp = json.loads((Path(tmp.name) / "agents" / "agt_x" / "mcp.json").read_text())
            self.assertIn("--channel", mcp["mcpServers"]["takama"]["args"])
        finally:
            launch.CLAUDE_WORK_ROOT = saved
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
