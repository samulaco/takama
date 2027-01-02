"""Reading how full a seat's context is from each CLI's own session log (token counts only)."""
import json
import tempfile
import unittest
from pathlib import Path

from agents import context_fill


class ContextFill(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_claude_reads_the_newest_main_thread_usage(self):
        cwd = "/Users/owner/Documents/Home/Projects/Night Ferry/runtime_files/work/agt_x"
        folder = self.root / "-Users-owner-Documents-Home-Projects-Night-Ferry-runtime-files-work-agt-x"
        folder.mkdir(parents=True)
        lines = [{"type": "assistant", "message": {"usage": {"input_tokens": 10, "output_tokens": 5}}},
                 {"type": "assistant", "message": {"usage": {"input_tokens": 1000, "cache_creation_input_tokens": 200,
                                                            "cache_read_input_tokens": 3000, "output_tokens": 50}}},
                 {"type": "assistant", "isSidechain": True, "message": {"usage": {"input_tokens": 999999}}},
                 {"type": "assistant", "message": {"model": "<synthetic>", "usage": {"input_tokens": 0}}},
                 {"type": "system", "subtype": "turn_duration"}]
        (folder / "sess-1.jsonl").write_text("\n".join(json.dumps(l) for l in lines))
        self.assertEqual(context_fill.claude(cwd, "sess-1", root=self.root), (4250, context_fill.CLAUDE_WINDOW))
        self.assertIsNone(context_fill.claude(cwd, "missing", root=self.root))

    def test_codex_reads_the_newest_token_count(self):
        day = self.root / "2026" / "10" / "27"
        day.mkdir(parents=True)
        events = [{"type": "event_msg", "payload": {"type": "token_count", "info": {
                      "last_token_usage": {"total_tokens": 1200}, "model_context_window": 475000}}},
                  {"type": "event_msg", "payload": {"type": "token_count", "info": {
                      "last_token_usage": {"total_tokens": 80696}, "total_token_usage": {"total_tokens": 999999},
                      "model_context_window": 475000}}},
                  {"type": "event_msg", "payload": {"type": "task_complete"}}]
        (day / "rollout-2026-10-27T01-00-00-thread-1.jsonl").write_text("\n".join(json.dumps(e) for e in events))
        self.assertEqual(context_fill.codex("thread-1", root=self.root), (80696, 475000))

    def test_a_brand_or_seat_without_a_session_log_reports_nothing(self):
        self.assertIsNone(context_fill.fill({"provider": "hermes", "session": "s"}))
        self.assertIsNone(context_fill.fill({"provider": "codex", "session": None}))


if __name__ == "__main__":
    unittest.main()
