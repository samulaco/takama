"""term.py: host-owned terminals over real ptys (no provider CLIs)."""
import base64
import os
import re
import sys
import threading
import time
import unittest
from unittest import mock

from agents import term


def text(read):
    return base64.b64decode(read["data"]).decode("utf-8", "replace")


def wait_for(fn, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(0.05)
    return fn()


class TermTests(unittest.TestCase):
    def setUp(self):
        self.terms = term.Terminals()

    def tearDown(self):
        for agent in list(self.terms.live()):
            self.terms.stop(agent)

    def open_cat(self, agent="agt_a"):
        return self.terms.open(agent, ["/bin/cat"], "/tmp")

    def test_one_runtime_per_agent_and_reconnect_reuses_it(self):
        first, created = self.open_cat()
        again, created_again = self.open_cat()
        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertIs(first, again)

    def test_only_the_lease_holder_types_in_order_and_duplicates_are_not_retyped(self):
        t, _ = self.open_cat()
        t.take_lease("view1")
        t.write("view1", 1, b"hello\n")
        self.assertEqual(t.write("view1", 1, b"hello\n"), 1)
        with self.assertRaises(term.TermError):
            t.write("view1", 3, b"skip\n")
        with self.assertRaises(term.TermError):
            t.write("view2", 1, b"intruder\n")
        out = wait_for(lambda: text(t.read(0, wait=0.2)).count("hello") >= 2 and text(t.read(0, wait=0)))
        self.assertEqual(out.count("hello"), 2)
        self.assertNotIn("intruder", out)

    def test_taking_over_the_lease_resets_the_sequence(self):
        t, _ = self.open_cat()
        t.take_lease("view1")
        t.write("view1", 1, b"a\n")
        t.take_lease("view2")
        self.assertEqual(t.write("view2", 1, b"b\n"), 1)
        with self.assertRaises(term.TermError):
            t.write("view1", 2, b"c\n")

    def test_reader_resumes_from_its_offset_and_resyncs_after_history_is_dropped(self):
        t, _ = self.open_cat()
        t.take_lease("v")
        t.write("v", 1, b"one\n")
        first = wait_for(lambda: (lambda r: r if "one" in text(r) else None)(t.read(0, wait=0.2)))
        t.write("v", 2, b"two\n")
        second = wait_for(lambda: (lambda r: r if "two" in text(r) else None)(t.read(first["end"], wait=0.2)))
        self.assertNotIn("one", text(second))
        self.assertFalse(second["resync"])
        with mock.patch.object(term, "HISTORY_BYTES", 8):
            t.write("v", 3, b"0123456789abcdef\n")
            wait_for(lambda: t.read(0, wait=0)["start"] > 0)
        self.assertTrue(t.read(0, wait=0)["resync"])
        self.assertTrue(t.read(0, epoch=t.epoch + 1, wait=0)["resync"])

    def test_input_and_size_limits(self):
        t, _ = self.open_cat()
        t.take_lease("v")
        with self.assertRaises(term.TermError):
            t.write("v", 1, b"x" * (term.MAX_INPUT + 1))
        with self.assertRaises(term.TermError):
            t.resize(5, 40)
        t.resize(100, 30)
        self.assertEqual(t.size, (100, 30))

    def test_stop_ends_the_group_and_descendants_that_left_it(self):
        script = ("import subprocess,sys,time;"
                  "p=subprocess.Popen(['/bin/sleep','60'],start_new_session=True);"
                  "print('GRANDCHILD',p.pid,flush=True);time.sleep(60)")
        t, _ = self.terms.open("agt_b", [sys.executable, "-c", script], "/tmp")
        out = wait_for(lambda: re.search(r"GRANDCHILD (\d+)", text(t.read(0, wait=0.2))))
        grandchild = int(out.group(1))
        self.assertTrue(term._pid_alive(grandchild))
        self.assertTrue(self.terms.stop("agt_b"))
        self.assertTrue(wait_for(lambda: not term._pid_alive(grandchild)))
        self.assertIsNone(self.terms.get("agt_b"))

    def test_child_environment_is_an_allowlist(self):
        with mock.patch.dict(os.environ, {"TAKAMA_SECRET_TOKEN": "x", "HOME": "/h"}):
            env = term.child_env({"EXTRA": "1"})
        self.assertNotIn("TAKAMA_SECRET_TOKEN", env)
        self.assertEqual(env["HOME"], "/h")
        self.assertEqual(env["EXTRA"], "1")
        self.assertEqual(env["TERM"], "xterm-256color")

    def test_argv_must_be_absolute(self):
        with self.assertRaises(ValueError):
            term.PtyProcess(["cat"], "/tmp", lambda d: None)

    def test_descendants_walks_the_parent_tree(self):
        ps = "  10 1\n  11 10\n  12 11\n  13 1\n  14 12\n"
        self.assertEqual(sorted(term.descendants(10, ps)), [11, 12, 14])

    def test_input_a_program_will_not_read_never_blocks_output(self):
        live, _ = self.terms.open("agt_busy", ["/bin/sh", "-c", "while true; do echo xxxxxxxxxxxxxxxxxxxx; done"], "/tmp")
        live.take_lease("viewer1")
        with mock.patch.object(term, "WRITE_STALL", 0.5):
            outcome = []

            def paste():
                try:
                    live.write("viewer1", 1, b"yyyyyyyyyyyyyyyyyyyyyyyyyyyyyy\n" * 2000)
                    outcome.append("typed")
                except term.TermError as exc:
                    outcome.append(str(exc))
            worker = threading.Thread(target=paste, daemon=True)
            worker.start()
            read = []
            reader = threading.Thread(target=lambda: read.append(live.read(0, wait=0)), daemon=True)
            reader.start()
            reader.join(3)
            self.assertTrue(read, "reading output was blocked by a stuck input write")
            worker.join(5)
            self.assertFalse(worker.is_alive(), "the stuck write never gave up")
        if outcome and outcome[0] != "typed":
            self.assertIn("not accepting input", outcome[0])
            self.assertEqual(live.seq, 0)


if __name__ == "__main__":
    unittest.main()
