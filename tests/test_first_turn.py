"""A Codex seat's first task runs inside its start, so it has no session until it is done. It is working, not stuck."""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from server import owner_api
from agents import providers
from agents import workers


def event(kind, **item):
    return json.dumps({"type": "item.started", "item": {"type": kind, **item}})


class Steps(unittest.TestCase):
    def said(self, kind, **item):
        return providers.CodexCLI(binary="codex").step_words(event(kind, **item))

    def test_a_step_is_said_in_a_few_words_and_never_shows_a_command(self):
        self.assertEqual(self.said("command_execution", command="/bin/zsh -lc 'cd cut && ffmpeg -i secret.mp4 out.mp4'"), "Cutting video")
        self.assertEqual(self.said("command_execution", command="bash -lc 'rg password .'"), "Looking through files")
        self.assertEqual(self.said("command_execution", command="make it"), "Running a command")
        self.assertEqual(self.said("file_change", changes=[{"path": "/a/b/Story Plan.md"}, {"path": "/a/c.md"}]), "Editing Story Plan.md and 1 more")
        self.assertEqual(self.said("web_search", query="door  hinges"), "Looking up “door hinges”")
        self.assertEqual(self.said("mcp_tool_call", tool="read_board"), "Using read board")
        self.assertIsNone(self.said("agent_message", text="private words"))
        self.assertIsNone(providers.CodexCLI(binary="codex").step_words("plain output"))

    def test_the_first_task_reports_its_steps_while_it_runs_and_still_gives_the_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "codex"
            fake.write_text("#!/bin/sh\necho '" + json.dumps({"type": "thread.started", "thread_id": "t-9"}) + "'\necho '"
                            + event("reasoning") + "'\n")
            fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
            codex, heard = providers.CodexCLI(binary=str(fake)), []
            codex.on_step = lambda cwd, words: heard.append((os.path.basename(cwd), words))
            session = codex.start(providers.LaunchSpec(name="x", cwd=tmp, prompt="go"))
        self.assertEqual(session, "t-9")
        self.assertEqual(heard, [(os.path.basename(tmp), "Thinking")])


class FirstTurn(unittest.TestCase):
    agent = {"id": "agt_x", "name": "Editor", "role": "worker", "session": None, "busy": False}

    def condition(self, **changes):
        sup = workers.Supervisor.__new__(workers.Supervisor)
        sup.host = type("H", (), {"_waking": {}, "terms": None})()
        return sup._condition({**self.agent, **changes})

    def test_its_first_task_is_work_not_a_late_start(self):
        self.assertEqual(self.condition(), "start")
        self.assertEqual(self.condition(first_turn="2026-12-15T18:08:10+00:00"), "busy")
        self.assertEqual(owner_api._agent_state({**self.agent, "first_turn": "now"}, frozenset()), "running")


if __name__ == "__main__":
    unittest.main()
