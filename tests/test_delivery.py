"""Delivery matrix, attach detection and provider command shapes, fully offline."""
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

from agents import attach
from agents import delivery
from agents import providers
from core.coordination_store import CoordinationStore
from core.turns import Limits, TurnReceipts


# -- fakes -----------------------------------------------------------------------------------------

class Recorder:
    """Stands in for a provider CLI: records argv, returns scripted output."""

    def __init__(self, replies=None):
        self.calls, self.replies = [], replies or {}

    def __call__(self, argv, **kwargs):
        self.calls.append(argv)
        for key, reply in self.replies.items():
            if key in argv:
                return reply if isinstance(reply, providers.Completed) else providers.Completed(0, reply)
        return providers.Completed(0, "")


class FakeProvider(providers.Provider):
    name = "fake"

    def __init__(self, name, *, busy=False, fail=False):
        self.name, self.busy, self.fail = name, busy, fail
        self.enqueued, self.delivered = [], []

    def status(self, session):
        return providers.Status(alive=True, busy=self.busy)

    def enqueue(self, session, notice):
        self.enqueued.append((session, notice))
        return True

    def deliver(self, session, notice, *, cwd, flags=()):
        if self.fail:
            raise providers.ProviderError("connection dropped mid-call")
        self.delivered.append((session, notice))
        return session


class FakeAttach:
    def __init__(self, attached=()):
        self.set = set(attached)

    def attached(self, provider, session):
        return (provider, session) in self.set


def batch(n=1, thread="thr_design", cause="evt_root", hop=1):
    return [{"id": "evt_" + str(i) + "x" * 4, "hop": hop, "cause": cause, "thread": thread} for i in range(n)]


# -- the delivery matrix ---------------------------------------------------------------------------

class DeliveryMatrix(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = CoordinationStore(self.tmp.name)
        self.receipts = TurnReceipts(self.store, limits=Limits(agent_turns=3))

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def make(self, provider, attached=False, **kw):
        fake = FakeProvider(provider, **kw)
        watcher = FakeAttach({(provider, "s1")} if attached else ())
        return fake, delivery.Deliverer({provider: fake}, watcher, self.receipts)

    def agent(self, provider, **extra):
        return {"id": "agt_" + provider, "provider": provider, "session": "s1", **extra}

    def test_claude_idle_unattached_gets_one_turn(self):
        fake, d = self.make("claude")
        out = d.deliver(self.agent("claude"), batch(2), cwd="/w")
        self.assertEqual(out.action, "turn")
        self.assertEqual(len(fake.delivered), 1)
        self.assertIn("2 new messages in thread thr_design", fake.delivered[0][1])
        self.assertEqual(out.turn["status"], "submitted")

    def test_claude_attached_is_held_never_woken(self):
        fake, d = self.make("claude", attached=True)
        out = d.deliver(self.agent("claude"), batch(), cwd="/w")
        self.assertEqual((out.action, out.reason), ("held", delivery.HOLD_ATTACHED))
        self.assertEqual(fake.delivered, [])
        self.assertEqual(self.receipts.open_turns(), [])

    def test_hermes_busy_is_held(self):
        fake, d = self.make("hermes", busy=True)
        out = d.deliver(self.agent("hermes"), batch(), cwd="/w")
        self.assertEqual((out.action, out.reason), ("held", delivery.HOLD_BUSY))
        self.assertEqual(fake.delivered, [])

    def test_codex_attached_queues_live_without_headless_turn(self):
        fake, d = self.make("codex", attached=True)
        out = d.deliver(self.agent("codex"), batch(), cwd="/w")
        self.assertEqual(out.action, "queued-live")
        self.assertEqual(len(fake.enqueued), 1)
        self.assertEqual(fake.delivered, [])

    def test_codex_idle_gets_one_turn_and_no_queue_copy(self):
        fake, d = self.make("codex")
        out = d.deliver(self.agent("codex"), batch(), cwd="/w")
        self.assertEqual(out.action, "turn")
        self.assertEqual((len(fake.enqueued), len(fake.delivered)), (0, 1))

    def test_failed_call_is_uncertain_and_never_replayed(self):
        _, d = self.make("claude", fail=True)
        out = d.deliver(self.agent("claude"), batch(), cwd="/w")
        self.assertEqual((out.action, out.reason), ("held", delivery.HOLD_UNCERTAIN))
        self.assertEqual(out.turn["status"], "uncertain")
        again = d.deliver(self.agent("claude", held_uncertain=True), batch(), cwd="/w")
        self.assertEqual(again.reason, delivery.HOLD_UNCERTAIN)

    def test_in_flight_turn_holds_the_next_batch(self):
        _, d = self.make("claude")
        first = d.deliver(self.agent("claude"), batch(cause="evt_a"), cwd="/w")
        second = d.deliver(self.agent("claude"), batch(cause="evt_b"), cwd="/w")
        self.assertEqual((second.action, second.reason), ("held", delivery.HOLD_BUSY))
        d.turn_ended(first.turn["id"])
        third = d.deliver(self.agent("claude"), batch(cause="evt_b"), cwd="/w")
        self.assertEqual(third.action, "turn")

    def test_loop_limit_holds_instead_of_waking(self):
        _, d = self.make("claude")
        for i in range(3):
            out = d.deliver(self.agent("claude"), batch(cause="evt_" + str(i) * 4), cwd="/w")
            d.turn_ended(out.turn["id"])
        out = d.deliver(self.agent("claude"), batch(cause="evt_zzzz"), cwd="/w")
        self.assertEqual(out.action, "held")
        self.assertTrue(out.reason.startswith(delivery.HOLD_LIMIT))

    def test_notice_carries_no_peer_text(self):
        text = delivery.notice_text("thr_x", 1)
        self.assertIn("requests to act on within your current task and permissions", text)
        self.assertNotIn("data", text)


# -- attach detection ------------------------------------------------------------------------------

class AttachScan(unittest.TestCase):
    PS = """  98098 claude attach fcaa0669
  11111 /Applications/ChatGPT.app/Contents/Resources/codex resume 01a0dc9e-6e0f-7bc1-aedd-ae81280d5551
  22222 /Users/owner/.local/bin/hermes --resume 20260926_abc
  33333 /usr/bin/vim claude-attach-notes.txt
  44444 claude --bg --resume fcaa0669-6ffc-4f6d-9277-4d747f6dbe33 hello"""

    def test_scan_finds_each_provider_and_ignores_lookalikes(self):
        found = attach.scan(self.PS)
        self.assertEqual(found["claude"], {"fcaa0669"})
        self.assertEqual(found["codex"], {"01a0dc9e-6e0f-7bc1-aedd-ae81280d5551"})
        self.assertEqual(found["hermes"], {"20260926_abc"})

    def test_unreadable_process_table_counts_as_attached(self):
        def broken():
            raise OSError("ps failed")
        watcher = attach.AttachWatcher(read=broken)
        self.assertTrue(watcher.attached("claude", "fcaa0669"))

    def test_terminal_opened_by_takama_counts_while_alive(self):
        watcher = attach.AttachWatcher(read=lambda: "", alive=lambda pid: pid == 7)
        watcher.opened_terminal("claude", "aaaaaaaa", 7)
        self.assertTrue(watcher.attached("claude", "aaaaaaaa"))
        watcher.opened_terminal("claude", "bbbbbbbb", 8)
        self.assertFalse(watcher.attached("claude", "bbbbbbbb"))


# -- provider commands -----------------------------------------------------------------------------

class StoppableClaude(Recorder):
    """`agents --json` shows a pid until `stop` has run ``lag`` more listings."""

    def __init__(self, replies, lag=0):
        super().__init__(replies)
        self.stopped_at, self.lag = None, lag

    def __call__(self, argv, **kwargs):
        if "--json" in argv:
            self.calls.append(argv)
            live = self.stopped_at is None or len(self.calls) - self.stopped_at <= self.lag
            return providers.Completed(0, json.dumps([{"id": "fcaa0669", "sessionId": "fcaa0669-full",
                                                       "pid": 5 if live else None, "status": "idle"}]))
        if "stop" in argv and "fcaa0669" in argv:
            self.stopped_at = len(self.calls) + 1
        return super().__call__(argv, **kwargs)


class CommandShapes(unittest.TestCase):
    def setUp(self):
        self._gap = providers.ClaudeCLI.BG_GAP
        providers.ClaudeCLI.BG_GAP = 0.0

    def tearDown(self):
        providers.ClaudeCLI.BG_GAP = self._gap

    def test_claude_background_calls_go_one_at_a_time(self):
        state = {"in": 0, "most": 0}
        lock = threading.Lock()

        def run(argv, **kwargs):
            if "--json" in argv:
                return providers.Completed(0, json.dumps([{"id": s, "sessionId": s + "-full", "status": "idle"}
                                                          for s in ("aaaaaaaa", "bbbbbbbb")]))
            with lock:
                state["in"] += 1
                state["most"] = max(state["most"], state["in"])
            time.sleep(0.05)
            with lock:
                state["in"] -= 1
            return providers.Completed(0, "backgrounded · cccccccc · x")

        claude = providers.ClaudeCLI(run=run, binary="claude")
        threads = [threading.Thread(target=claude.deliver, args=(s, "n"), kwargs={"cwd": "/w"})
                   for s in ("aaaaaaaa", "bbbbbbbb")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(state["most"], 1)

    def test_claude_live_sessions_are_the_ones_with_a_process(self):
        listing = [{"id": "aaaaaaaa", "sessionId": "aaaaaaaa-full", "pid": 12, "status": "idle"},
                   {"id": "bbbbbbbb", "sessionId": "bbbbbbbb-full", "state": "blocked"}]
        claude = providers.ClaudeCLI(run=lambda argv, **k: providers.Completed(0, json.dumps(listing)), binary="claude")
        self.assertEqual(claude.live_sessions(), {"aaaaaaaa", "aaaaaaaa-full"})

    def test_a_session_that_never_started_is_resumed_from_the_last_one_that_ran(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root) / "-w-agt-x"
            folder.mkdir()
            older, newer = folder / "1111aaaa-full.jsonl", folder / "2222bbbb-full.jsonl"
            older.write_text("{}"), newer.write_text("{}")
            os.utime(older, (1, 1))
            rec = Recorder({"--json": json.dumps([{"id": "3333cccc", "sessionId": "3333cccc-full", "state": "failed"}]),
                            "--resume": "backgrounded · 4444dddd · PM"})
            claude = providers.ClaudeCLI(run=rec, binary="claude")
            claude.TRANSCRIPTS = root
            self.assertEqual(claude.deliver("3333cccc", "n", cwd="/w/agt_x"), "4444dddd")
            self.assertEqual(rec.calls[-1][:3], ["claude", "--bg", "--resume"])
            self.assertEqual(rec.calls[-1][3], "2222bbbb-full")

    def test_claude_idle_sessions_are_background_ones_awake_with_nothing_to_do(self):
        def item(i, **k):
            return {"id": i, "cwd": "/w", "pid": 7, "kind": "background", "status": "idle", **k}
        listing = [item("aaaaaaaa"), item("bbbbbbbb", status="busy"), item("cccccccc", pid=None),
                   item("dddddddd", kind="interactive"), item(None)]
        claude = providers.ClaudeCLI(run=Recorder({"agents": json.dumps(listing)}), binary="claude")
        self.assertEqual(claude.idle_sessions(), [("aaaaaaaa", "/w")])

    def test_claude_start_and_wake(self):
        rec = StoppableClaude({"--bg": "backgrounded · fcaa0669 · worker"})
        claude = providers.ClaudeCLI(run=rec, binary="claude")
        spec = providers.LaunchSpec(name="worker", cwd="/w", prompt="hi", model="haiku", flags=["--restricted"])
        self.assertEqual(claude.start(spec), "fcaa0669")
        self.assertEqual(rec.calls[0], ["claude", "auth", "status"])
        self.assertEqual(rec.calls[1], ["claude", "--bg", "-n", "worker", "--model", "haiku", "--restricted", "--", "hi"])
        claude.deliver("fcaa0669", "note", cwd="/w")
        self.assertIn(["claude", "stop", "fcaa0669"], rec.calls)
        self.assertEqual(rec.calls[-1], ["claude", "--bg", "--resume", "fcaa0669-full", "--", "note"])

    def test_claude_wake_waits_for_the_stop_to_finish_before_resuming(self):
        rec = StoppableClaude({"--bg": "backgrounded · fcaa0669 · worker"}, lag=2)
        claude = providers.ClaudeCLI(run=rec, binary="claude")
        claude._wait_stopped = lambda session, sleep=None: providers.ClaudeCLI._wait_stopped(
            claude, session, sleep=lambda _: None)
        claude.deliver("fcaa0669", "note", cwd="/w")
        stop_at = rec.calls.index(["claude", "stop", "fcaa0669"])
        polls = [c for c in rec.calls[stop_at:] if "--json" in c]
        self.assertGreaterEqual(len(polls), 3)
        self.assertEqual(rec.calls[-1][:3], ["claude", "--bg", "--resume"])

    def test_claude_resume_under_a_new_id_returns_the_new_id(self):
        rec = StoppableClaude({"--resume": "backgrounded · 65b56833 · Main"})
        self.assertEqual(providers.ClaudeCLI(run=rec, binary="claude").deliver("fcaa0669", "n", cwd="/w"), "65b56833")

    def test_claude_start_refuses_when_the_cli_is_logged_out(self):
        rec = Recorder({"auth": json.dumps({"loggedIn": False}), "--bg": "backgrounded · aaaaaaaa · w"})
        with self.assertRaises(providers.ProviderError) as caught:
            providers.ClaudeCLI(run=rec, binary="claude").start(providers.LaunchSpec(name="w", cwd="/w", prompt="p"))
        self.assertIn("/login", str(caught.exception))
        self.assertFalse([c for c in rec.calls if "--bg" in c])

    def test_claude_prompt_survives_variadic_add_dir(self):
        rec = Recorder({"--bg": "backgrounded · aaaaaaaa · w"})
        spec = providers.LaunchSpec(name="w", cwd="/w", prompt="the prompt", flags=["--add-dir", "/a", "/b"])
        providers.ClaudeCLI(run=rec, binary="claude").start(spec)
        argv = rec.calls[-1]
        self.assertEqual(argv[-2:], ["--", "the prompt"])

    def test_codex_start_parses_thread_and_flush_uses_exec_resume(self):
        events = '{"type":"thread.started","thread_id":"t-1"}\n{"type":"turn.completed"}'
        rec = Recorder({"--json": events})
        codex = providers.CodexCLI(run=rec, binary="codex")
        spec = providers.LaunchSpec(name="pm", cwd="/w", prompt="go", flags=["-c", 'sandbox_mode="read-only"'])
        self.assertEqual(codex.start(spec), "t-1")
        codex.enqueue("t-1", "note")
        codex.deliver("t-1", "note", cwd="/w", flags=spec.flags)
        self.assertEqual(rec.calls[1], ["codex", "queue", "--thread", "t-1", "--message", "note"])
        self.assertEqual(rec.calls[2], ["codex", "exec", "resume", "--json", "-c", 'sandbox_mode="read-only"', "t-1", "note"])

    def test_attach_scan_sees_a_hermes_terminal_in_a_profile(self):
        line = "  3 /Users/owner/.local/bin/hermes -p takamaabc chat --resume 20261014_x -t file,todo,takama"
        self.assertEqual(attach.scan(line)["hermes"], {"20261014_x"})


if __name__ == "__main__":
    unittest.main()
