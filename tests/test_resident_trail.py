"""Hotaru's line of thought, his notes for the owner, and waking when Aki opens."""
import json
from datetime import datetime, timezone
from unittest import mock

from agents import resident_home as home
from agents import session_words
from core import studio_base
from resident import resident_notes
from resident import resident_trail
import takama_mcp
from host_case import only_own_tests
import test_resident_self as self_base


def iso(at):
    return datetime.fromtimestamp(at, timezone.utc).isoformat().replace("+00:00", "Z")


@only_own_tests
class TrailTests(self_base.SelfTests):
    def lines(self, **more):
        return self.r.owner({"resident": "trail", **more})

    def kinds(self):
        return [x["kind"] for x in self.lines()["lines"]]

    # -- his line of thought -----------------------------------------------------------------------

    def test_each_step_is_a_line_with_its_reason(self):
        self.assertEqual(self.kinds(), ["woke"])
        for args in ({"action": "keep", "what": "salt that sings"}, {"action": "take", "what": "an edge that drifts", "because": "one moved"}):
            self.now += 60
            self.r.mind.tool(args)
        self.now += 60
        self.r.mind.tool({"action": "read"})
        self.r.research({"question": "Why does sand ripple?", "expect": "The wind"})
        self.now += 60
        self.r.rest({"minutes": 30, "note": "go on with the edge"})
        lines = {x["kind"]: x for x in self.lines()["lines"]}
        self.assertEqual(list(lines), ["woke", "kept", "took", "asked", "rests"])
        self.assertEqual((lines["took"]["what"], lines["took"]["because"]), ("an edge that drifts", "one moved"))
        self.assertEqual((lines["asked"]["expected"], lines["asked"]["found"]), ("The wind", "Found. https://a.example"))
        self.assertEqual((lines["rests"]["what"], lines["rests"]["minutes"]), ("go on with the edge", 30))

    def test_things_he_opens_one_after_another_stand_together(self):
        for name in ("a.png", "b.png"):
            (self.root / "Projects/w" / name).write_text("x")
            self.now += 60
            self.me.saw(["Projects/w/" + name])
        self.assertEqual([x["paths"] for x in self.lines()["lines"] if x["kind"] == "looked"], [["Projects/w/a.png", "Projects/w/b.png"]])
        self.now += resident_trail.TOGETHER + 1
        self.me.saw(["Projects/w/still.png"])
        self.assertEqual(self.kinds().count("looked"), 2)

    def test_what_he_made_stands_with_the_picture_of_that_version(self):
        (self.mine / "edge.html").write_text("<p>1")
        self.r.keeper.shoot = lambda page, name, target: target.write_bytes(b"png")
        with mock.patch("resident.resident_record.threading.Thread") as thread:
            self.r.keeper.keep()
        thread.call_args.kwargs["target"]()
        made = [x for x in self.lines()["lines"] if x["kind"] == "made"]
        self.assertEqual([(x["path"], x["what"]) for x in made], [("Projects/Hotaru/edge.html", "new")])
        self.assertTrue(made[0]["picture"].endswith("edge.html.png"))

    def test_older_lines_come_when_asked_and_the_oldest_steps_go_first(self):
        with mock.patch.object(resident_trail, "KEPT", 6), mock.patch.object(resident_trail, "PAGE", 4):
            for i in range(9):
                self.now += 60
                self.r.trail.add("kept", str(i))
            view = self.lines()
            self.assertEqual(([x["what"] for x in view["lines"]], view["more"]), (["5", "6", "7", "8"], True))
            view = self.lines(before=view["lines"][0]["at"])
            self.assertEqual(([x["what"] for x in view["lines"]], view["more"]), (["3", "4"], False))
        with self.assertRaises(studio_base.ToolError):
            self.lines(before="now")

    # -- his own words -----------------------------------------------------------------------------

    def log(self, *events):
        path = self.root / "session.jsonl"
        with path.open("a") as f:
            for event in events:
                f.write(json.dumps(event) + "\n")
        return path

    def claude(self, text, kind="text", **more):
        return {"type": "assistant", "timestamp": iso(self.now), "message": {"model": "m", "content": [{"type": kind, kind: text}]}, **more}

    def test_his_words_come_from_his_own_session_and_once(self):
        path = self.log({"type": "user", "timestamp": iso(self.now), "message": {"content": "assistant"}}, self.claude("The gap is what holds it."),
                        self.claude("A helper's words", isSidechain=True), self.claude("", "thinking"), self.claude("Maybe wider.", "thinking"))
        with mock.patch.object(session_words, "log", return_value=path):
            self.assertEqual([(x["kind"], x["what"]) for x in self.lines()["lines"][1:]], [("said", "The gap is what holds it."), ("thinking", "Maybe wider.")])
            self.now += 5
            with path.open("a") as f:
                f.write(json.dumps(self.claude("Half a li"))[:40])
            self.assertEqual(len(self.kinds()), 3, "a line still being written waits")
            path.write_text("")
            self.log(self.claude("Wider, then."))
            self.r.trail._log = (None, None, 0)
            self.assertEqual(self.lines()["lines"][-1]["what"], "Wider, then.")
            self.r.trail._log = (None, None, 0)
            self.assertEqual(len(self.kinds()), 4, "the same words are kept once")

    def test_codex_words_and_summaries_are_read_too(self):
        entry = lambda payload: {"type": "response_item", "timestamp": iso(self.now), "payload": payload}
        path = self.log(entry({"type": "message", "role": "user", "content": [{"type": "input_text", "text": "assistant"}]}),
                        entry({"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "I try nine marks."}]}),
                        entry({"type": "reasoning", "summary": [{"type": "summary_text", "text": "Fewer marks"}]}), entry({"type": "reasoning", "summary": []}))
        words, end = session_words.read(path)
        self.assertEqual([(w["kind"], w["what"]) for w in words], [("said", "I try nine marks."), ("thinking", "Fewer marks")])
        self.assertEqual((end, session_words.read(path, end)[0]), (path.stat().st_size, []))

    def test_a_brand_without_a_log_shows_only_the_steps(self):
        self.assertIsNone(session_words.log({"provider": "gemini", "session": "s", "cwd": "/x"}))
        self.assertIsNone(session_words.log({"provider": "claude", "session": "s", "cwd": "/x"}, claude_root=self.root))

    # -- notes for the owner -----------------------------------------------------------------------

    def note(self, action, **args):
        return self.r.notes.tool({"action": action, **args})

    def test_a_note_stands_until_it_is_put_away_and_waits_for_nothing(self):
        self.note("leave", text="Could you leave me  a photo of the sea?", path="Projects/w/still.png")
        note = self.r.view()["notes"][0]
        self.assertEqual((note["text"], note["path"], note["read"], note["away"]), ("Could you leave me a photo of the sea?", "Projects/w/still.png", None, False))
        self.assertEqual(self.r.needs(), [])
        self.assertIn("note", self.kinds())
        self.assertIn("has not opened it", self.note("read")["notes"][0]["robin"])
        self.r.owner({"resident": "hotaru", "notes": "read"})
        self.r.owner({"resident": "hotaru", "notes": "read"})
        lines, heard = self.me.news()
        self.assertEqual(lines, ["Robin read your note: Could you leave me a photo of the sea?"], "told once")
        self.assertTrue(self.r.owner({"resident": "hotaru", "note": note["id"], "away": True})["notes"][0]["away"])
        self.assertFalse(self.r.owner({"resident": "hotaru", "note": note["id"], "away": False})["notes"][0]["away"])
        self.assertEqual(self.note("take_back", id=note["id"])["notes"], [])

    def test_a_note_names_only_a_file_he_may_open_and_there_is_room_for_a_few(self):
        for bad in ({"text": ""}, {"text": "x" * 401}, {"text": "x", "path": "Me/Me.md"}, {"text": "x", "path": "../x"}, {"text": "x", "to": "Main"}):
            with self.assertRaises(studio_base.ToolError):
                self.note("leave", **bad)
        for i in range(resident_notes.STANDING):
            self.note("leave", text=str(i))
        with self.assertRaises(studio_base.ToolError):
            self.note("leave", text="one more")

    def test_the_note_tool_is_his_alone(self):
        for role, has in (("resident", True), ("pm", False), ("main", False)):
            self.assertEqual("leave_note" in {t["name"] for t in takama_mcp.listed(role)}, has, role)

    # -- opening Aki -------------------------------------------------------------------------------

    def test_opening_aki_wakes_him_after_he_was_let_rest(self):
        self.r.clock = lambda: self.now
        self.r.owner({"resident": "hotaru", "awake": False})
        self.now += 120
        self.assertEqual(self.r.view()["why"], "resting")
        self.r.opened()
        self.assertTrue(self.r.record()["on"])
        self.assertTrue(self.r.tick(self.now), "a new stretch begins")

    def test_opening_aki_ends_his_own_rest(self):
        self.r.clock = lambda: self.now
        self.r.rest({"minutes": 600})
        self.now += 120
        self.assertEqual(self.r.view()["why"], "resting by choice")
        self.r.opened()
        self.assertTrue(self.r.tick(self.now))

    def test_opening_aki_tries_again_after_a_start_that_failed(self):
        self.s.update(home.AGENT, failed="Login expired")
        self.r.opened()
        self.r._starting = None
        with mock.patch.object(self.r, "_wake") as wake:
            self.r.tick(self.now)
            self.r.tick(self.now)
        wake.assert_called_once_with()

    def test_someone_who_never_woke_sleeps_until_the_first_wake(self):
        self.s.store.commit({"resident": {home.KEY: None, "self": None}})
        self.r.opened()
        self.assertFalse(self.r.record()["on"])
        self.assertFalse(self.r.tick(self.now))
