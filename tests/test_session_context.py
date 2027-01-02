"""How full an agent's conversation is, read from its CLI's own session log."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from core import costs


class SessionContext(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def claude(self, cwd, session, usages):
        folder = self.root / re.sub(r"[^A-Za-z0-9]", "-", cwd)
        folder.mkdir(parents=True)
        lines = [{"type": "assistant", "message": {"id": "m%d" % n, "usage": u}} for n, u in enumerate(usages)]
        (folder / (session + ".jsonl")).write_text("\n".join(json.dumps(line) for line in lines))

    def test_claude_is_as_full_as_its_last_message_read_and_wrote(self):
        self.claude("/work/a", "s1", [{"input_tokens": 10, "cache_read_input_tokens": 1000, "output_tokens": 5},
                                      {"input_tokens": 20, "cache_creation_input_tokens": 300, "cache_read_input_tokens": 50_000,
                                       "output_tokens": 80}])
        agent = {"provider": "claude", "cwd": "/work/a", "session": "s1", "model": "sonnet"}
        self.assertEqual(costs.session_context(agent, claude_root=self.root), {"used": 50_400, "window": 200_000})
        self.assertEqual(costs.session_context({**agent, "model": "opus[1m]"}, claude_root=self.root)["window"], 1_000_000)
        self.assertEqual(costs.claude_total("/work/a", "s1", root=self.root), {"tokens": 415, "cached": 51_000})

    def test_codex_says_both_numbers_itself(self):
        folder = self.root / "2026" / "12" / "27"
        folder.mkdir(parents=True)
        info = {"last_token_usage": {"total_tokens": 90_000}, "model_context_window": 272_000,
                "total_token_usage": {"total_tokens": 500_000, "cached_input_tokens": 400_000}}
        (folder / "rollout-x-s2.jsonl").write_text(json.dumps({"type": "event_msg", "payload": {"type": "token_count", "info": info}}))
        agent = {"provider": "codex", "session": "s2"}
        self.assertEqual(costs.session_context(agent, codex_root=self.root), {"used": 90_000, "window": 272_000})

    def test_one_with_no_log_or_no_session_reports_nothing(self):
        self.assertIsNone(costs.session_context({"provider": "claude", "cwd": "/none", "session": "s"}, claude_root=self.root))
        self.assertIsNone(costs.session_context({"provider": "hermes", "session": "s"}))
        self.assertIsNone(costs.session_context({"provider": "codex"}))


if __name__ == "__main__":
    unittest.main()
