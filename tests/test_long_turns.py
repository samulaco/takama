"""A long turn: TAKAMA lets it work, ends it when it goes quiet or runs too long, and the agent goes on afterwards."""
import io
import json
import os
import stat
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from agents import providers
import takama_step
import test_studio

STARTED = json.dumps({"type": "thread.started", "thread_id": "t-9"})
STEP = json.dumps({"type": "item.completed", "item": {"type": "reasoning"}})
ROOM = 2  # seconds


class HeadlessLimits(unittest.TestCase):
    def codex(self, body):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        fake = Path(tmp.name) / "codex"
        fake.write_text("#!/bin/sh\n" + body)
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        watch = mock.patch.object(providers, "WATCH", .05)
        watch.start()
        self.addCleanup(watch.stop)
        return providers.CodexCLI(binary=str(fake))

    def test_a_quiet_turn_ends_and_says_so(self):
        codex = self.codex("echo '" + STEP + "'\nsleep 30\n")
        with mock.patch.object(providers, "QUIET_LIMIT", ROOM), self.assertRaises(providers.TurnEnded) as caught:
            codex.deliver("t-9", "hello", cwd=self.tmp)
        self.assertIn("no sign of work", str(caught.exception))
        self.assertIn("reasoning", caught.exception.out)

    def test_steps_keep_it_alive_until_the_longest_time(self):
        codex = self.codex("while true; do echo '" + STEP + "'; sleep .1; done\n")
        started = time.monotonic()
        with mock.patch.object(providers, "QUIET_LIMIT", ROOM), mock.patch.object(providers, "TURN_LIMIT", ROOM + 1), \
                self.assertRaises(providers.TurnEnded) as caught:
            codex.deliver("t-9", "hello", cwd=self.tmp)
        self.assertIn("had worked", str(caught.exception))
        self.assertGreater(time.monotonic() - started, ROOM + .9)

    def test_a_step_reported_by_a_hook_counts_as_work(self):
        codex = self.codex("sleep 1.2\n")
        codex.last_step = lambda cwd: time.time()
        with mock.patch.object(providers, "QUIET_LIMIT", .4):
            self.assertEqual(codex.deliver("t-9", "hello", cwd=self.tmp), "t-9")

    def test_a_first_turn_that_ends_keeps_its_session(self):
        codex = self.codex("echo '" + STARTED + "'\nsleep 30\n")
        with mock.patch.object(providers, "QUIET_LIMIT", ROOM):
            self.assertEqual(codex.start(providers.LaunchSpec(name="x", cwd=self.tmp, prompt="go")), "t-9")

    def test_a_failed_turn_gives_the_reason_codex_gave(self):
        said = "You\u2019ve hit your usage limit. Upgrade to Pro, or try again at 9:20 PM."
        failed = json.dumps({"type": "turn.failed", "error": {"message": said}})
        aside = "echo 'Reading additional input from stdin. Close stdin to start the turn.' >&2\n"
        for body in ("echo '" + STARTED + "'\necho '" + failed + "'\n",
                     "echo '" + json.dumps({"type": "error", "message": said}) + "'\n"):
            codex = self.codex(aside + body + "exit 1\n")
            for call in (lambda: codex.start(providers.LaunchSpec(name="x", cwd=self.tmp, prompt="go")),
                         lambda: codex.deliver("t-9", "hello", cwd=self.tmp)):
                with self.assertRaises(providers.ProviderError) as caught:
                    call()
                self.assertEqual(str(caught.exception), "codex exec failed: " + said)
        codex = self.codex(aside + "exit 1\n")
        with self.assertRaises(providers.ProviderError) as caught:
            codex.deliver("t-9", "hello", cwd=self.tmp)
        self.assertIn("additional input", str(caught.exception), "without a reason, what it printed")

    def test_takama_can_end_a_turn_from_its_own_step(self):
        codex = self.codex("echo '" + STEP + "'\nsleep 30\n")
        codex.on_step = lambda cwd, words: threading.Thread(target=codex.end, args=("t-9", "enough")).start()
        with self.assertRaises(providers.TurnEnded) as caught:
            codex.deliver("t-9", "hello", cwd=self.tmp)
        self.assertEqual(str(caught.exception), "enough")
        self.assertEqual(codex._ending, {})


class Afterwards(unittest.TestCase):
    def test_the_agent_rests_and_the_next_message_continues_it(self):
        fixture = test_studio.Studio()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        s, seat, notices = fixture.s, test_studio.DESIGNER, []

        def deliver(session, notice, *, cwd, flags=()):
            notices.append(notice)
            if len(notices) == 1:
                raise providers.TurnEnded("it showed no sign of work for 30 minutes")
            threading.Thread(target=s.turn_ended, args=(session,)).start()
            return session

        def until(true):
            end = time.monotonic() + 4
            while not true() and time.monotonic() < end:
                time.sleep(.01)
            self.assertTrue(true())
        fixture.fake.deliver, fixture.fake.synchronous = deliver, False
        s.assign(test_studio.PM, seat, "Draw the first study.")
        until(lambda: s.agent(seat).get("cut"))
        s.turn_ended(seat)
        self.assertFalse(s.agent(seat)["held_uncertain"] or s.agent(seat).get("paused"), "nothing waits for the owner")
        s.assign(test_studio.PM, seat, "Go on with it.")
        until(lambda: len(notices) == 2)
        self.assertIn("TAKAMA ended your last turn because it showed no sign of work", notices[1])
        until(lambda: not s.agent(seat).get("cut"))


class ClaudeStep(unittest.TestCase):
    def test_the_hook_stops_the_turn_when_takama_says_so(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as access:
            json.dump({"url": "http://127.0.0.1:1", "token": "t"}, access)
        self.addCleanup(os.unlink, access.name)
        reply = SimpleNamespace(read=lambda: json.dumps({"result": {"messages": [], "more": 0, "end": "enough"}}).encode())
        with mock.patch("sys.stdout", new=io.StringIO()) as said:
            takama_step.main(["x", access.name], stdin=io.StringIO("{}"), open_url=lambda *a, **k: reply)
        out = json.loads(said.getvalue())
        self.assertIs(out["continue"], False)
        self.assertIn("enough", out["stopReason"])
