"""Tests of how the host sees in Codex's own log that a queued turn finished."""
import json
import tempfile
import unittest
from pathlib import Path

from agents.providers import CodexCLI


class CodexLog(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.log = Path(root.name) / "2026" / "12" / "24" / "rollout-1-thread.jsonl"
        self.log.parent.mkdir(parents=True)
        self.log.write_text("")
        self.codex = CodexCLI(binary="codex", sessions_root=root.name)

    def add(self, at, kind="task_complete", end="\n"):
        with open(self.log, "a") as handle:
            handle.write(json.dumps({"timestamp": at, "type": "event_msg", "payload": {"type": kind}},
                                    separators=(",", ":")) + end)

    def finished(self, since):
        return self.codex.completed_since("thread", since)

    def test_only_a_turn_finished_after_the_moment_counts(self):
        self.add("2026-12-24T10:00:00.000Z")
        self.add("2026-12-24T12:00:00.000Z", kind="agent_message")
        self.assertTrue(self.finished("2026-12-24T09:00:00.000Z"))
        self.assertFalse(self.finished("2026-12-24T11:00:00.000Z"))

    def test_a_turn_that_finishes_between_two_looks_is_seen(self):
        self.assertFalse(self.finished("2026-12-24T09:00:00.000Z"))
        self.add("2026-12-24T10:00:00.000Z", end="")
        self.finished("2026-12-24T09:00:00.000Z")
        with open(self.log, "a") as handle:
            handle.write("\n")
        self.assertTrue(self.finished("2026-12-24T09:00:00.000Z"))
        self.assertTrue(self.finished("2026-12-24T09:00:00.000Z"), "still known when nothing was added")

    def test_a_log_that_was_replaced_is_read_again(self):
        self.add("2026-12-24T10:00:00.000Z")
        self.add("2026-12-24T10:30:00.000Z")
        self.assertTrue(self.finished("2026-12-24T10:10:00.000Z"))
        self.log.write_text("")
        self.add("2026-12-24T10:00:00.000Z")
        self.assertFalse(self.finished("2026-12-24T10:10:00.000Z"))

    def test_an_unknown_thread_has_finished_nothing(self):
        self.assertFalse(self.codex.completed_since("other", ""))


if __name__ == "__main__":
    unittest.main()
