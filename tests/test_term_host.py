"""Terminals inside TAKAMA over HTTP, stopping an agent, stale signals and routing.

Real ptys run /bin/cat in place of a provider's terminal; the provider adapters are fakes.
"""
import base64
import json
import os
import socket
import tempfile
import threading
import time
import unittest
import unittest.mock
import urllib.error
import urllib.request
from pathlib import Path

from agents import attach
from agents import delivery
import host as host_mod
from agents import providers
from studio import studio as studio_mod
from core import threads
from core.coordination_store import CoordinationStore
from core.turns import TurnReceipts
from host_case import AnyHost, fake_mailroom
from core import bus


class CatAdapter(providers.Provider):
    """Opens /bin/cat as the 'interactive' session; records stops and wakes."""

    def __init__(self, name, live=True, needs_live=False):
        self.name = name
        self.binary = "/bin/cat"
        self.live, self.needs_live_process = live, needs_live
        self.stopped, self.woken = [], []

    def interactive_argv(self, session, *, cwd, flags=()):
        return ["/bin/cat"]

    def alive(self, session):
        return self.live

    def deliver(self, session, notice, *, cwd, flags=()):
        self.woken.append((session, notice, list(flags)))
        self.live = True
        return session + "-2"

    def status(self, session):
        return providers.Status(alive=self.live, busy=False)

    def stop(self, session):
        self.stopped.append(session)


# -- terminals over HTTP ---------------------------------------------------------------------------

class TermHostTests(AnyHost):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.store = CoordinationStore(root / "state")
        self.mail = fake_mailroom()
        self.claude, self.codex = CatAdapter("claude"), CatAdapter("codex")
        self.watcher = attach.AttachWatcher(read=lambda: "")
        deliverer = delivery.Deliverer({"claude": self.claude, "codex": self.codex}, self.watcher,
                                       TurnReceipts(self.store))
        self.studio = studio_mod.Studio(self.store, threads.ThreadBook(self.store), self.mail, deliverer)
        self.studio.add_world("w", root / "Projects" / "W")
        self.studio.register("agt_cl", name="claudie", role="pm", world="w", provider="claude",
                             session="cl", cwd="/tmp")
        self.studio.register("agt_cx", name="codexy", role="worker", world="w", provider="codex",
                             session="cx", cwd="/tmp", parent="agt_cl")
        self.studio.update("agt_cl", flags=["--restricted"])
        self.tokens = host_mod.Tokens(self.store)
        self.host = host_mod.Host(self.studio, self.tokens, adapters={"claude": self.claude, "codex": self.codex})
        self.serve()

    def req(self, method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        hdrs = {"Content-Type": "application/json", "Authorization": "Bearer " + self.host.owner_token}
        hdrs.update(headers or {})
        request = urllib.request.Request(self.url + path, data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def type_(self, agent, viewer, seq, text):
        return self.req("POST", "/api/owner/term/" + agent + "/input",
                        {"viewer": viewer, "seq": seq, "data": base64.b64encode(text.encode()).decode()})

    def read_until(self, agent, needle, offset=0):
        deadline = time.monotonic() + 5
        seen = ""
        while time.monotonic() < deadline:
            status, body = self.req("GET", "/api/owner/term/" + agent + "/read?from=" + str(offset) + "&wait=0.5")
            self.assertEqual(status, 200, body)
            seen = base64.b64decode(body["data"]).decode("utf-8", "replace")
            if needle in seen:
                return body, seen
        self.fail("never saw " + repr(needle) + " in " + repr(seen))

    def test_open_type_read_and_reconnect_uses_the_same_runtime(self):
        status, opened = self.req("POST", "/api/owner/term/open", {"agent": "agt_cx", "viewer": "viewA1"})
        self.assertEqual(status, 200, opened)
        self.assertEqual(self.type_("agt_cx", "viewA1", 1, "hello\n")[0], 200)
        self.read_until("agt_cx", "hello")
        pid = self.host.terms.get("agt_cx").proc.pid
        status, again = self.req("POST", "/api/owner/term/open", {"agent": "agt_cx", "viewer": "viewB2"})
        self.assertEqual(status, 200)
        self.assertEqual(self.host.terms.get("agt_cx").proc.pid, pid)
        self.assertEqual(again["epoch"], opened["epoch"])
        status, body = self.type_("agt_cx", "viewA1", 2, "late\n")
        self.assertEqual(status, 409, body)
        self.assertEqual(self.type_("agt_cx", "viewB2", 1, "from b\n")[0], 200)

    def test_a_question_in_a_terminal_waits_for_the_owner_until_it_is_answered(self):
        def waits():
            state = self.host.robin_state()
            need = next((n for n in state["needs"] if n["kind"] == "terminal"), None)
            self.assertEqual(next(a for a in state["agents"] if a["id"] == "agt_cx")["asks"], need is not None)
            return need

        def until(there):
            deadline = time.monotonic() + 5
            while (waits() is not None) != there:
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            return waits()
        self.req("POST", "/api/owner/term/open", {"agent": "agt_cx", "viewer": "viewA1"})
        self.type_("agt_cx", "viewA1", 1, "Overwrite notes.md? [y/N] ")
        self.read_until("agt_cx", "[y/N]")
        self.assertIsNone(waits(), "it counts once it has stayed for a moment")
        time.sleep(1.1)
        need = waits()
        self.assertIsNotNone(need, "one look is enough by then")
        self.assertEqual((need["agent"], need["world"], need["title"], need["asked"], need["options"]),
                         ("agt_cx", "w", "codexy\u2019s terminal waits for your choice", "Overwrite notes.md? [y/N]", []))
        self.assertEqual(waits()["at"], need["at"], "the same question keeps its time")
        self.req("POST", "/api/owner/term/agt_cx/detach", {"viewer": "viewA1"})
        self.assertIsNotNone(waits(), "nobody looks at it now, and it still waits")
        self.host.vault = Path(self.tmp.name)
        told = next(w for w in self.host.open_now()["waiting_for_robin"] if w["who"] == "codexy")
        self.assertNotIn("notes.md", json.dumps(told), "an agent hears that it waits, not what the terminal shows")
        self.req("POST", "/api/owner/term/open", {"agent": "agt_cx", "viewer": "viewA1"})
        self.type_("agt_cx", "viewA1", 1, "y\ndone\n")
        until(False)

    def test_open_marks_the_session_attached_so_delivery_holds_or_queues(self):
        self.req("POST", "/api/owner/term/open", {"agent": "agt_cx", "viewer": "viewA1"})
        self.assertTrue(self.watcher.attached("codex", "cx"))

    def test_attached_seat_exposes_busy_and_waiting_independently_of_its_view(self):
        self.req("POST", "/api/owner/term/open", {"agent": "agt_cx", "viewer": "viewA1"})
        self.req("POST", "/api/owner/term/agt_cx/detach", {"viewer": "viewA1"})
        def view():
            return next(a for a in self.host.robin_state()["agents"] if a["id"] == "agt_cx")
        self.assertEqual((view()["state"], view()["busy"], view()["waiting_on"]), ("background", False, None))
        self.studio.update("agt_cx", busy=True)
        self.assertTrue(view()["busy"])
        self.studio.waiting["agt_cx"] = "agt_cl"
        self.assertEqual(view()["waiting_on"], "claudie")

    def test_detaching_a_codex_view_keeps_its_runtime_but_a_claude_view_closes(self):
        self.req("POST", "/api/owner/term/open", {"agent": "agt_cx", "viewer": "viewA1"})
        self.req("POST", "/api/owner/term/agt_cx/detach", {"viewer": "viewA1"})
        self.assertIsNotNone(self.host.terms.get("agt_cx"))
        self.req("POST", "/api/owner/term/open", {"agent": "agt_cl", "viewer": "viewA1"})
        self.req("POST", "/api/owner/term/agt_cl/detach", {"viewer": "viewA1"})
        self.assertIsNone(self.host.terms.get("agt_cl"))
        self.assertEqual(self.claude.stopped, [])

    def test_a_claude_session_without_a_process_is_resumed_with_its_flags_first(self):
        self.claude.live, self.claude.needs_live_process = False, True
        status, body = self.req("POST", "/api/owner/term/open", {"agent": "agt_cl", "viewer": "viewA1"})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.claude.woken[0][2], ["--restricted"])
        agent = self.studio.agent("agt_cl")
        self.assertEqual(agent["session"], "cl-2")
        self.assertEqual(agent["generation"], 1)

    # -- refusals, stops, stale signals ------------------------------------------------------------

    def test_stopped_agent_cannot_open_and_bad_viewer_is_refused(self):
        self.studio.update("agt_cx", stopped=True)
        self.assertEqual(self.req("POST", "/api/owner/term/open", {"agent": "agt_cx", "viewer": "viewA1"})[0], 409)
        self.assertEqual(self.req("POST", "/api/owner/term/open", {"agent": "agt_cl", "viewer": "x"})[0], 400)

    def test_cross_origin_browser_mutations_are_refused(self):
        status, _ = self.req("POST", "/api/owner/term/open", {"agent": "agt_cx", "viewer": "viewA1"},
                             headers={"Origin": "http://evil.example"})
        self.assertEqual(status, 403)
        status, _ = self.req("POST", "/api/owner/term/open", {"agent": "agt_cx", "viewer": "viewA1"},
                             headers={"Origin": self.url})
        self.assertEqual(status, 200)

    def test_terminal_endpoints_need_robins_token(self):
        request = urllib.request.Request(self.url + "/api/owner/term/agt_cx/read", method="GET")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(caught.exception.code, 401)

    def test_stop_agent_ends_terminal_and_provider_then_shows_stopped(self):
        self.req("POST", "/api/owner/term/open", {"agent": "agt_cx", "viewer": "viewA1"})
        pid = self.host.terms.get("agt_cx").proc.pid
        status, body = self.req("POST", "/api/owner/stop", {"agent": "agt_cx"})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.codex.stopped, ["cx"])
        self.assertIsNone(self.host.terms.get("agt_cx"))
        state = {a["id"]: a["state"] for a in body["state"]["agents"]}
        self.assertEqual(state["agt_cx"], "resting")
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_stale_turn_signal_from_an_earlier_session_is_rejected(self):
        token = self.tokens.issue("agt_cl")
        self.studio.update("agt_cl", busy=True, session="newsess")
        request = urllib.request.Request(self.url + "/api/signal/turn-ended", method="POST",
                                         data=json.dumps({"ok": True, "session": "oldsess-full-id"}).encode(),
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(caught.exception.code, 409)
        self.assertTrue(self.studio.agent("agt_cl")["busy"])
        request = urllib.request.Request(self.url + "/api/signal/turn-ended", method="POST",
                                         data=json.dumps({"ok": True, "session": "newsess-full-id"}).encode(),
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
        urllib.request.urlopen(request, timeout=5).read()
        self.assertFalse(self.studio.agent("agt_cl")["busy"])


# -- routing and adapters --------------------------------------------------------------------------

class RoutingAndAdapterTests(unittest.TestCase):
    def test_workers_reach_main_only_through_their_pm(self):
        s = studio_mod.Studio.__new__(studio_mod.Studio)
        main = {"role": "main", "world": "desk"}
        pm = {"role": "pm", "world": "w"}
        worker = {"role": "worker", "world": "w"}
        self.assertFalse(s._reachable(worker, main))
        self.assertTrue(s._reachable(pm, main))
        self.assertTrue(s._reachable(main, worker))
        self.assertTrue(s._reachable(worker, pm))

    def test_codex_interactive_argv_keeps_the_grant_and_pins_approval(self):
        codex = providers.CodexCLI(run=lambda *a, **k: None, binary="/x/codex")
        flags = ["--skip-git-repo-check", "-c", 'sandbox_mode="workspace-write"',
                 "-c", 'sandbox_workspace_write.writable_roots=["/g"]', "-c", "mcp_servers.takama.command=\"py\""]
        argv = codex.interactive_argv("t-1", cwd="/w", flags=flags)
        self.assertEqual(argv[:5], ["/x/codex", "resume", "t-1", "-C", "/w"])
        self.assertNotIn("--skip-git-repo-check", argv)
        self.assertIn('sandbox_workspace_write.writable_roots=["/g"]', argv)
        self.assertEqual(argv[-2:], ["-a", "never"])

    def test_claude_commands_use_a_private_long_lived_token_file_when_present(self):
        tmp = tempfile.TemporaryDirectory()
        path = Path(tmp.name) / "tok"
        self.assertEqual(providers.claude_env(str(path)), {})
        path.write_text("sk-test-value\n")
        os.chmod(path, 0o644)
        self.assertEqual(providers.claude_env(str(path)), {})
        os.chmod(path, 0o600)
        self.assertEqual(providers.claude_env(str(path)), {"CLAUDE_CODE_OAUTH_TOKEN": "sk-test-value"})
        seen = {}
        def run(argv, **kwargs):
            seen.update(kwargs.get("env") or {})
            return providers.Completed(0, '{"loggedIn": true}')
        with unittest.mock.patch.dict(os.environ, {"TAKAMA_CLAUDE_TOKEN_FILE": str(path)}):
            providers.ClaudeCLI(run=run, binary="/x/claude").logged_in()
        self.assertEqual(seen.get("CLAUDE_CODE_OAUTH_TOKEN"), "sk-test-value")
        tmp.cleanup()

    def test_a_port_in_time_wait_is_free_but_a_live_listener_is_not(self):
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        port = srv.getsockname()[1]
        srv.listen()
        self.assertFalse(bus.port_free(port))
        client = socket.create_connection(("127.0.0.1", port))
        conn, _ = srv.accept()
        conn.close()
        client.close()
        srv.close()
        time.sleep(0.1)
        self.assertTrue(bus.port_free(port))

    def test_codex_stop_interrupts_a_running_headless_turn(self):
        tmp = tempfile.TemporaryDirectory()
        fake = Path(tmp.name) / "codex"
        fake.write_text("#!/bin/sh\n/bin/sleep 30 &\nwait\n")
        fake.chmod(0o755)
        codex = providers.CodexCLI(binary=str(fake))
        errors = []
        worker = threading.Thread(target=lambda: self._turn(codex, errors), daemon=True)
        started = time.monotonic()
        worker.start()
        deadline = time.monotonic() + 5
        while "t-9" not in codex._live and time.monotonic() < deadline:
            time.sleep(0.05)
        proc = codex._live["t-9"]
        codex.stop("t-9")
        worker.join(5)
        self.assertLess(time.monotonic() - started, 10)
        self.assertTrue(errors)
        self.assertIsNotNone(proc.poll())
        tmp.cleanup()

    @staticmethod
    def _turn(codex, errors):
        try:
            codex.deliver("t-9", "note", cwd="/tmp")
        except providers.ProviderError as exc:
            errors.append(exc)


if __name__ == "__main__":
    unittest.main()
