"""Host HTTP API, the stdio MCP server as a real subprocess, signals and concurrent pumps."""
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from agents import delivery
import host as host_mod
from server import host_http
from server import owner_api
from agents import providers
from studio import studio as studio_mod
import takama_mcp
from core import threads
from core.coordination_store import CoordinationStore
from core.turns import TurnReceipts
from host_case import AnyHost, fake_mailroom
import takama_signal

HERE = Path(__file__).resolve().parents[1]
A, B, C = "agt_alpha", "agt_bravo", "agt_charlie"


class SlowSync(providers.Provider):
    """A synchronous provider (like headless Codex) whose turns take a while."""
    name = "slow"
    synchronous = True

    def __init__(self, seconds):
        self.seconds, self.turns = seconds, []

    def status(self, session):
        return providers.Status(alive=False, busy=False)

    def deliver(self, session, notice, *, cwd, flags=()):
        self.turns.append((session, time.monotonic()))
        time.sleep(self.seconds)
        return session


class NotAttached:
    def attached(self, provider, session):
        return False


# -- the HTTP API ----------------------------------------------------------------------------------

class HostTests(AnyHost):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.store = CoordinationStore(root / "state")
        self.slow = SlowSync(0.6)
        self.mail = fake_mailroom()
        deliverer = delivery.Deliverer({"slow": self.slow}, NotAttached(), TurnReceipts(self.store))
        self.studio = studio_mod.Studio(self.store, threads.ThreadBook(self.store), self.mail, deliverer)
        self.studio.add_world("w", root / "Projects" / "W")
        for agent in (A, B, C):
            self.studio.register(agent, name=agent[4:], role="worker", world="w", provider="slow", session=agent)
        self.tokens = host_mod.Tokens(self.store)
        self.token_a = self.tokens.issue(A)
        self.host = host_mod.Host(self.studio, self.tokens)
        self.serve()

    def post(self, path, body, token=None):
        request = urllib.request.Request(self.url + path, data=json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json",
                                                  **({"Authorization": "Bearer " + token} if token else {})})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_tools_need_an_agent_token_and_identity_comes_from_it(self):
        self.assertEqual(self.post("/api/tool/peers", {})[0], 401)
        self.assertEqual(self.post("/api/tool/peers", {}, token="tak_forged")[0], 401)
        status, body = self.post("/api/tool/peers", {"as": B}, token=self.token_a)
        self.assertEqual(status, 200)
        self.assertEqual(sorted(p["id"] for p in body["result"]), [B, C])

    def test_tool_refusals_come_back_as_agent_readable_errors(self):
        status, body = self.post("/api/tool/assign", {"worker": B, "brief": "x"}, token=self.token_a)
        self.assertEqual(status, 200)
        self.assertIn("hierarchy", body["error"])

    def test_a_seat_whose_turn_is_one_call_shows_as_working_until_it_returns(self):
        def view():
            return next(x for x in owner_api.state(self.studio, attached=frozenset())["agents"] if x["id"] == B)
        seen, deliver = [], self.slow.deliver
        self.slow.deliver = lambda *a, **k: (seen.append(view()), deliver(*a, **k))[1]
        thread = self.studio.book.open("w", Path(self.tmp.name) / "Projects" / "W", "one", [A, B])
        self.studio.post(A, thread["id"], "hello")
        self.studio.pump(B)
        self.assertEqual([(v["busy"], v["state"], bool(v["since"])) for v in seen], [(True, "running", True)])
        self.assertEqual((view()["busy"], self.studio.turns), (False, {}))

    def test_robin_endpoints_refuse_agent_tokens(self):
        self.assertEqual(self.post("/api/owner/anything", {}, token=self.token_a)[0], 401)

    def read(self, path, has=None):
        """The owner's read of `path`: (status, body or None, the answer's name). `has` names the answer already held."""
        request = urllib.request.Request(self.url + path, headers={
            "Authorization": "Bearer " + self.host.owner_token, **({"If-None-Match": has} if has is not None else {})})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read()), response.headers.get("ETag")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read() or None, exc.headers.get("ETag")

    def test_a_read_the_page_already_has_comes_back_as_304_with_no_body(self):
        status, state, tag = self.read("/api/owner/state")
        self.assertEqual((status, tag), (200, None))
        status, first, tag = self.read("/api/owner/state", has='"-"')
        self.assertEqual((status, first["agents"], bool(tag)), (200, state["agents"], True))
        time.sleep(0.01)
        self.assertEqual(self.read("/api/owner/state", has=tag), (304, None, tag))
        thread = self.studio.book.open("w", Path(self.tmp.name) / "Projects" / "W", "one", [A, B])
        self.studio.post(A, thread["id"], "hello")
        status, after, new = self.read("/api/owner/state", has=tag)
        self.assertEqual((status, new != tag, bool(new)), (200, True, True))
        self.assertNotEqual(after["now"], first["now"])
        self.assertEqual(self.read("/api/owner/state", has=new)[0], 304)
        status, rooms, other = self.read("/api/owner/threads?world=w", has=new)
        self.assertEqual((status, other != new), (200, True))
        self.assertEqual(self.read("/api/owner/threads?world=w", has=other)[0], 304)
        self.assertEqual(self.read("/api/owner/thread/" + thread["id"], has=other)[0], 200)

    def test_an_answer_keeps_its_name_while_only_the_clock_moves(self):
        one = {"now": "2026-12-26T10:00:00", "agents": [{"id": "a", "busy": False}], "needs": []}
        self.assertEqual(host_http.fingerprint(one), host_http.fingerprint({**one, "now": "2026-12-26T10:00:04"}))
        self.assertEqual(host_http.fingerprint(one), host_http.fingerprint({"needs": [], "agents": [{"busy": False, "id": "a"}]}))
        self.assertNotEqual(host_http.fingerprint(one), host_http.fingerprint({**one, "needs": [1]}))
        self.assertNotEqual(host_http.fingerprint({"entries": [{"now": 1}]}), host_http.fingerprint({"entries": [{"now": 2}]}))
        self.assertEqual(host_http.fingerprint([1, 2]), host_http.fingerprint([1, 2]))

    def test_oversized_body_is_refused(self):
        request = urllib.request.Request(self.url + "/api/tool/peers", data=b"x" * (host_mod.MAX_BODY + 1),
                                         method="POST", headers={"Authorization": "Bearer " + self.token_a})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=10)
        self.assertEqual(caught.exception.code, 413)

    def test_a_bad_content_length_is_refused_not_waited_on(self):
        for value in ("-1", "abc"):
            with socket.create_connection(("127.0.0.1", self.server.server_address[1]), timeout=5) as sock:
                sock.sendall(("POST /api/tool/peers HTTP/1.1\r\nHost: 127.0.0.1:" + str(self.server.server_address[1])
                              + "\r\nContent-Length: " + value + "\r\n\r\n").encode())
                self.assertIn(b" 400 ", sock.recv(200).split(b"\r\n")[0] + b" ")

    # -- the MCP server ----------------------------------------------------------------------------

    def test_mcp_server_process_round_trip(self):
        env = {"PATH": os.environ["PATH"]}
        access = Path(self.tmp.name) / "access.json"
        access.write_text(json.dumps({"url": self.url, "token": self.token_a}))
        lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                 {"jsonrpc": "2.0", "method": "notifications/initialized"},
                 {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                 {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "peers", "arguments": {}}}]
        proc = subprocess.run([sys.executable, str(HERE / "takama_mcp.py"), "--access", str(access)], env=env, capture_output=True, text=True,
                              input="\n".join(json.dumps(l) for l in lines) + "\n", timeout=30)
        replies = [json.loads(l) for l in proc.stdout.splitlines()]
        self.assertEqual([r["id"] for r in replies], [1, 2, 3])
        self.assertEqual(replies[0]["result"]["serverInfo"]["name"], "takama")
        self.assertIn("ask", [t["name"] for t in replies[1]["result"]["tools"]])
        self.assertFalse(replies[2]["result"]["isError"])
        self.assertIn(B, replies[2]["result"]["content"][0]["text"])

    def test_mcp_reports_unreachable_host_as_tool_error(self):
        reply = takama_mcp.handle({"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                                   "params": {"name": "peers", "arguments": {}}},
                                  call=lambda n, a: takama_mcp.call_host(n, a, url="http://127.0.0.1:9", token="t"))
        self.assertTrue(reply["result"]["isError"])

    # -- turn-end signals --------------------------------------------------------------------------

    def test_turn_ended_signal_clears_busy(self):
        self.studio.update(A, busy=True)
        self.assertEqual(self.post("/api/signal/turn-ended", {"ok": True}, token=self.token_a)[0], 200)
        self.assertFalse(self.studio.agent(A)["busy"])

    def test_signal_script_posts_turn_end(self):
        self.studio.update(A, busy=True)
        config = Path(self.tmp.name) / "signal.json"
        config.write_text(json.dumps({"url": self.url, "token": self.token_a}))
        subprocess.run([sys.executable, str(HERE / "takama_signal.py"), str(config)], input="{}",
                       capture_output=True, text=True, timeout=30)
        self.assertFalse(self.studio.agent(A)["busy"])
        self.assertFalse(self.studio.agent(A).get("failed"))

    def test_signal_script_reports_the_cli_error_that_ended_the_turn(self):
        self.studio.update(A, busy=True)
        config = Path(self.tmp.name) / "signal.json"
        config.write_text(json.dumps({"url": self.url, "token": self.token_a}))
        transcript = Path(self.tmp.name) / "t.jsonl"
        reply = {"type": "assistant", "message": {"model": "claude-haiku", "content": [{"type": "text", "text": "fine"}]}}
        synthetic = {"type": "assistant", "isApiErrorMessage": True,
                     "message": {"model": "<synthetic>", "content": [{"type": "text", "text": "Login expired · Please run /login"}]}}
        transcript.write_text(json.dumps(reply) + "\n" + json.dumps(synthetic) + "\n")
        subprocess.run([sys.executable, str(HERE / "takama_signal.py"), str(config)],
                       input=json.dumps({"transcript_path": str(transcript)}), capture_output=True, text=True, timeout=30)
        agent = self.studio.agent(A)
        self.assertFalse(agent["busy"])
        self.assertEqual(agent["failed"], "Login expired · Please run /login")
        self.assertIsNone(self.studio.pump(A))

    def test_host_marks_a_claude_agent_failed_from_its_own_transcript(self):
        root = Path(self.tmp.name) / "claude-projects"
        folder = root / "-work-takama-app-agt-x"
        folder.mkdir(parents=True)
        self.studio.register("agt_x", name="X", role="worker", world="w", provider="claude",
                             session="abcd1234", cwd="/work/takama_app/agt.x")
        transcript = folder / "abcd1234-full-id.jsonl"
        ok = {"type": "assistant", "message": {"model": "claude-haiku", "content": [{"type": "text", "text": "hi"}]}}
        transcript.write_text(json.dumps(ok) + "\n")
        self.host.check_provider_errors(projects_root=root)
        self.assertFalse(self.studio.agent("agt_x").get("failed"))
        bad = {"type": "assistant", "isApiErrorMessage": True,
               "message": {"model": "<synthetic>", "content": [{"type": "text", "text": "Login expired · Please run /login"}]}}
        with transcript.open("a") as handle:
            handle.write(json.dumps(bad) + "\n")
        self.host.check_provider_errors(projects_root=root)
        self.assertEqual(self.studio.agent("agt_x")["failed"], "Login expired · Please run /login")

    def test_signal_script_ignores_an_error_the_agent_recovered_from(self):
        transcript = Path(self.tmp.name) / "t.jsonl"
        synthetic = {"type": "assistant", "message": {"model": "<synthetic>", "content": [{"type": "text", "text": "API Error"}]}}
        reply = {"type": "assistant", "message": {"model": "claude-haiku", "content": [{"type": "text", "text": "done"}]}}
        transcript.write_text(json.dumps(synthetic) + "\n" + json.dumps(reply) + "\n")
        self.assertIsNone(takama_signal.provider_error(str(transcript)))
        self.assertIsNone(takama_signal.provider_error(None))

    # -- pumps side by side ------------------------------------------------------------------------

    def test_one_slow_agent_does_not_block_the_others(self):
        thread = self.studio.book.open("w", Path(self.tmp.name) / "Projects" / "W", "all", [A, B, C])
        self.studio.post(A, thread["id"], "hello both")
        start = time.monotonic()
        for _ in range(40):
            self.host.pump_all()
            if len(self.slow.turns) >= 2:
                break
            time.sleep(0.02)
        started = {s: t - start for s, t in self.slow.turns}
        self.assertEqual(set(started), {B, C})
        self.assertLess(abs(started[B] - started[C]), 0.4, "second turn waited for the first")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and (self.studio.agent(B)["busy"] or self.studio.agent(C)["busy"]):
            time.sleep(0.05)
        self.assertFalse(self.studio.agent(B)["busy"])


# -- turns that never end --------------------------------------------------------------------------

class Background(providers.Provider):
    """A background provider (like claude --bg) whose status the test controls."""
    name = "bg"
    synchronous = False

    def __init__(self):
        self.busy, self.fail = True, False

    def status(self, session):
        if self.fail:
            raise providers.ProviderError("agents listing failed")
        return providers.Status(alive=True, busy=self.busy)


class BusyReconcile(unittest.TestCase):
    """A background agent stays busy until its Stop hook; a dead session must not hold mail forever."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = CoordinationStore(Path(self.tmp.name) / "state")
        self.bg = Background()
        deliverer = delivery.Deliverer({"bg": self.bg}, NotAttached(), TurnReceipts(self.store))
        self.studio = studio_mod.Studio(self.store, threads.ThreadBook(self.store), None, deliverer)
        self.studio.add_world("w", Path(self.tmp.name) / "W")
        self.studio.register(A, name="alpha", role="worker", world="w", provider="bg", session="s1")
        self.studio.update(A, busy=True)
        self.host = host_mod.Host(self.studio, host_mod.Tokens(self.store), adapters={"bg": self.bg})

    def tearDown(self):
        self.host.close()
        self.store.close()
        self.tmp.cleanup()

    def test_still_busy_stays_busy(self):
        self.host.reconcile_busy()
        self.assertTrue(self.studio.agent(A)["busy"])

    def test_idle_session_is_cleared(self):
        self.bg.busy = False
        self.host.reconcile_busy()
        self.assertFalse(self.studio.agent(A)["busy"])

    def test_unknown_status_keeps_holding(self):
        self.bg.busy, self.bg.fail = False, True
        self.host.reconcile_busy()
        self.assertTrue(self.studio.agent(A)["busy"], "unknown is treated as busy: holding is safe")

    def _open_turn(self, age):
        at = time.time() - age
        self.store.commit({"turns": {"trn_lost": {"id": "trn_lost", "agent": A, "events": [], "causes": [], "hop": 0,
                                                  "status": "submitted", "provider_turn": None, "reserved_at": at,
                                                  "updated_at": at, "detail": None}}})

    def test_a_turn_in_flight_waits_for_its_end_signal(self):
        self._open_turn(age=30)
        self.bg.busy = False
        self.host.reconcile_busy()
        self.assertTrue(self.studio.agent(A)["busy"], "the Stop hook may lag behind the provider's own status")

    def test_a_working_session_keeps_its_old_turn(self):
        self._open_turn(age=host_mod.TURN_LOST_AFTER + 60)
        self.host.reconcile_busy()
        self.assertTrue(self.studio.agent(A)["busy"])

    def test_a_turn_whose_session_stopped_long_ago_is_lost_and_held(self):
        self._open_turn(age=host_mod.TURN_LOST_AFTER + 60)
        self.bg.busy = False
        self.host.reconcile_busy()
        seat = self.studio.agent(A)
        self.assertFalse(seat["busy"])
        self.assertTrue(seat["held_uncertain"], "an unknown outcome is held for Robin, never replayed")
        self.assertEqual(self.studio.deliverer.receipts.turn("trn_lost")["status"], "uncertain")
        self.assertTrue(any("ended without finishing its turn" in a["text"]
                            for a in self.store.tables.get("activity", {}).values()))


class CutTurns(unittest.TestCase):
    """TAKAMA closed during a turn that ran inside it: nothing reports its end, so the next start closes it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = CoordinationStore(Path(self.tmp.name) / "state")
        self.codex = Background()
        self.codex.synchronous = True
        self.receipts = TurnReceipts(self.store)
        self.studio = studio_mod.Studio(self.store, threads.ThreadBook(self.store), None,
                                        delivery.Deliverer({"bg": self.codex}, NotAttached(), self.receipts))
        self.studio.add_world("w", Path(self.tmp.name) / "W")
        self.studio.register(A, name="alpha", role="worker", world="w", provider="bg", session="s1")
        notice = self.studio._notice_id("evt_entry", A)
        self.turn = self.receipts.reserve(A, [{"id": notice, "cause": "evt_cause", "hop": 0}])["id"]
        self.host = host_mod.Host(self.studio, host_mod.Tokens(self.store), adapters={"bg": self.codex})
        self.running = []
        looked = mock.patch.object(host_mod.launch, "survivors", lambda session: self.running)
        looked.start()
        self.addCleanup(looked.stop)

    def tearDown(self):
        self.host.close()
        self.store.close()
        self.tmp.cleanup()

    def status(self):
        self.host.close_cut_turns()
        return self.receipts.turn(self.turn)["status"]

    def test_an_unread_message_is_free_to_come_again(self):
        self.assertEqual(self.status(), "released")
        self.assertEqual(self.receipts.open_turns(A), [], "the seat takes messages again")
        self.assertIsNone(self.receipts.for_event(self.studio._notice_id("evt_entry", A), A))
        self.assertFalse(self.studio.agent(A)["held_uncertain"])

    def test_a_message_the_agent_had_read_does_not_come_again(self):
        self.store.commit({"consumed": {A + ":evt_entry": True}})
        self.assertEqual(self.status(), "completed")

    def test_a_turn_that_still_runs_is_left_alone(self):
        for self.running in ([4242], None):
            self.assertEqual(self.status(), "reserved", "running, or not known")

    def test_a_turn_of_this_host_is_left_alone(self):
        self.host.started_at = 0
        self.assertEqual(self.status(), "reserved")

    def test_a_message_queued_in_an_open_terminal_waits_for_it_but_not_for_a_replaced_session(self):
        self.receipts.submitted(self.turn, "queue:s1")
        self.assertEqual(self.status(), "submitted")
        self.studio.update(A, session="s2")
        self.assertEqual(self.status(), "released")

    def test_a_seat_that_got_the_text_itself_is_held_for_the_owner(self):
        self.codex.take_reply = lambda session: None
        self.assertEqual(self.status(), "uncertain")
        self.assertTrue(self.studio.agent(A)["held_uncertain"])

# -- closing ---------------------------------------------------------------------------------------

class ShutdownTests(unittest.TestCase):
    """Closing TAKAMA any way other than the page's Close dialog stops the agents."""

    class FakeHost:
        def __init__(self):
            self.quit_event = threading.Event()
            self.stopped_all = 0

        def stop_all_sessions(self):
            self.stopped_all += 1
            return ["Main"], []

    def _serve(self, fake, trigger):
        saved = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP)}
        stops = []
        original = host_mod.stop
        host_mod.stop = lambda *a: stops.append(a)
        try:
            threading.Timer(0.3, trigger).start()
            host_mod.serve_until_signal(fake, None, None)
        finally:
            host_mod.stop = original
            for s, handler in saved.items():
                signal.signal(s, handler)
        return stops

    def test_closing_the_launcher_window_stops_the_agents(self):
        fake = self.FakeHost()
        os.environ.pop("TAKAMA_KEEP_AGENTS", None)
        stops = self._serve(fake, lambda: os.kill(os.getpid(), signal.SIGHUP))
        self.assertEqual((fake.stopped_all, len(stops)), (1, 1))

    def test_the_close_dialog_choice_is_kept(self):
        fake = self.FakeHost()
        stops = self._serve(fake, fake.quit_event.set)
        self.assertEqual((fake.stopped_all, len(stops)), (0, 1))

    def test_only_a_host_the_launcher_started_closes_its_window(self):
        calls = []
        run = lambda command, **how: calls.append((command, how))
        with mock.patch.dict(os.environ):
            os.environ.pop("TAKAMA_LAUNCHER", None)
            self.assertFalse(host_mod.close_window("http://127.0.0.1:7387", run=run))
            self.assertEqual(calls, [])
            os.environ["TAKAMA_LAUNCHER"] = "1"
            with mock.patch.object(host_mod.sys, "platform", "darwin"):
                self.assertTrue(host_mod.close_window("http://127.0.0.1:7387", run=run))
        command, how = calls[0]
        self.assertEqual(command[-2], "http://127.0.0.1:7387")
        self.assertTrue(Path(command[3]).is_file())
        self.assertTrue(how["start_new_session"], "it must outlive the terminal it closes")

    def test_keep_agents_setting_leaves_them_running(self):
        fake = self.FakeHost()
        os.environ["TAKAMA_KEEP_AGENTS"] = "1"
        self.addCleanup(os.environ.pop, "TAKAMA_KEEP_AGENTS", None)
        self._serve(fake, lambda: os.kill(os.getpid(), signal.SIGTERM))
        self.assertEqual(fake.stopped_all, 0)


if __name__ == "__main__":
    unittest.main()
