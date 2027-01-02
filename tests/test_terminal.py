"""Opening an agent in Terminal. Every test passes a fake ``run``: no real osascript or Terminal starts."""
from __future__ import annotations

import os
import subprocess
import tempfile
import unittest

from agents.terminal import TerminalError, applescript_string, close_when_idle, open_in_terminal


class FakeResult:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class RecordingRun:
    """Stands in for subprocess.run: records every call, then returns/raises what it's told."""

    def __init__(self, result=None, exc=None):
        self.result = result if result is not None else FakeResult()
        self.exc = exc
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        if self.exc is not None:
            raise self.exc
        return self.result


def _make_executable(directory, name="agent-cli"):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\necho hi\n")
    os.chmod(path, 0o755)
    return path


class OpenInTerminalTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.binary = _make_executable(self.tmpdir.name)

    # -- opening -----------------------------------------------------------------------------------

    def test_happy_path_builds_exact_osascript_call_and_returns_display(self):
        run = RecordingRun(FakeResult(returncode=0, stdout="", stderr=""))
        argv = [self.binary, "attach", "abcd1234"]

        display = open_in_terminal(argv, run=run)

        expected_display = " ".join(argv)
        self.assertEqual(display, expected_display)

        self.assertEqual(len(run.calls), 1)
        called_argv, kwargs = run.calls[0]
        escaped = applescript_string(expected_display)
        expected_argv = [
            "osascript",
            "-e", 'tell application "Terminal" to activate',
            "-e", 'tell application "Terminal" to do script "' + escaped + '"',
        ]
        self.assertEqual(called_argv, expected_argv)
        self.assertIs(kwargs["stdin"], subprocess.DEVNULL)
        self.assertEqual(kwargs["timeout"], 15)
        self.assertTrue(kwargs["capture_output"])
        self.assertTrue(kwargs["text"])

    # -- closing the window ------------------------------------------------------------------------

    def test_a_window_to_close_goes_only_after_its_command_succeeds(self):
        run = RecordingRun()
        self.assertEqual(open_in_terminal([self.binary, "login"], close=True, run=run), self.binary + " login")
        script = run.calls[0][0][-1]
        self.assertIn(self.binary + " login && ", script)
        self.assertTrue(script.endswith('terminal.py \\"$(tty)\\" && exit"'), script)

    def test_the_closer_has_its_own_session_and_leaves_the_browser_alone(self):
        run = RecordingRun()
        self.assertTrue(close_when_idle("/dev/ttys009", run=run))
        command, how = run.calls[0]
        self.assertEqual(command[-2:], ["", "/dev/ttys009"])
        self.assertTrue(os.path.isfile(command[3]))
        self.assertTrue(how["start_new_session"], "or it would count as running in the window")
        self.assertFalse(close_when_idle("/dev/ttys009", run=RecordingRun(exc=OSError("no osascript"))))

    # -- the program's path ------------------------------------------------------------------------

    def test_relative_argv0_is_refused(self):
        run = RecordingRun()
        with self.assertRaises(TerminalError):
            open_in_terminal(["relative/agent-cli", "attach", "x"], run=run)
        self.assertEqual(run.calls, [])

    def test_missing_binary_is_refused(self):
        missing = os.path.join(self.tmpdir.name, "does-not-exist")
        run = RecordingRun()
        with self.assertRaises(TerminalError):
            open_in_terminal([missing, "attach", "x"], run=run)
        self.assertEqual(run.calls, [])

    def test_non_executable_file_is_refused(self):
        path = os.path.join(self.tmpdir.name, "not-executable")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("no shebang, no bits")
        os.chmod(path, 0o644)
        run = RecordingRun()
        with self.assertRaises(TerminalError):
            open_in_terminal([path, "attach", "x"], run=run)
        self.assertEqual(run.calls, [])

    # -- the other arguments -----------------------------------------------------------------------

    def test_shell_metacharacters_in_an_argument_are_refused(self):
        for bad_arg in ["a;b", "a$b", "a b", 'a"b', "a`b"]:
            with self.subTest(bad_arg=bad_arg):
                run = RecordingRun()
                with self.assertRaises(TerminalError):
                    open_in_terminal([self.binary, bad_arg], run=run)
                self.assertEqual(run.calls, [])

    # -- escaping ----------------------------------------------------------------------------------

    def test_applescript_string_escapes_backslash_before_quote(self):
        self.assertEqual(applescript_string("plain"), "plain")
        self.assertEqual(applescript_string('a"b'), 'a\\"b')
        self.assertEqual(applescript_string("a\\b"), "a\\\\b")
        self.assertEqual(applescript_string('a\\"b'), 'a\\\\\\"b')

    # -- when osascript fails ----------------------------------------------------------------------

    def test_nonzero_exit_raises_terminal_error_with_stderr_tail(self):
        long_stderr = "x" * 500 + "END"
        run = RecordingRun(FakeResult(returncode=1, stdout="", stderr=long_stderr))
        with self.assertRaises(TerminalError) as ctx:
            open_in_terminal([self.binary, "attach", "x"], run=run)
        message = str(ctx.exception)
        self.assertIn("END", message)
        self.assertIn(long_stderr[-200:], message)
        self.assertNotIn("x" * 201, message)

    def test_nonzero_exit_with_no_stderr_still_raises(self):
        run = RecordingRun(FakeResult(returncode=1, stdout="", stderr=""))
        with self.assertRaises(TerminalError):
            open_in_terminal([self.binary, "attach", "x"], run=run)

    def test_timeout_raises_terminal_error(self):
        run = RecordingRun(exc=subprocess.TimeoutExpired(cmd="osascript", timeout=15))
        with self.assertRaises(TerminalError):
            open_in_terminal([self.binary, "attach", "x"], run=run)

    def test_os_error_raises_terminal_error(self):
        run = RecordingRun(exc=OSError("osascript not found"))
        with self.assertRaises(TerminalError):
            open_in_terminal([self.binary, "attach", "x"], run=run)

    # -- each provider's command -------------------------------------------------------------------

    def test_claude_codex_hermes_shaped_argv_all_pass(self):
        variants = [
            [self.binary, "attach", "abcdef12"],
            [self.binary, "resume", "550e8400-e29b-41d4-a716-446655440000"],
            [self.binary, "--resume", "session-01"],
        ]
        for argv in variants:
            with self.subTest(argv=argv):
                run = RecordingRun(FakeResult(returncode=0))
                display = open_in_terminal(argv, run=run)
                self.assertEqual(display, " ".join(argv))
                self.assertEqual(len(run.calls), 1)


if __name__ == "__main__":
    unittest.main()
