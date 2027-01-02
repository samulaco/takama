"""Copying on the owner's card, Show in Finder, Main's starter instructions, tool retries and the report shape.

Nothing here runs /usr/bin/open or touches the real Trash: both are fakes.
"""
import io
import os
import tempfile
import threading
import urllib.error
import unittest
from pathlib import Path
from unittest import mock

import host as host_mod
from studio import launch
from server import owner_api
from work import reveal as reveal_mod
from studio import studio as studio_mod
import takama_mcp
import test_worlds
from work import worlds


class CopyFixture(test_worlds.Fixture):
    def setUp(self):
        test_worlds.Fixture.setUp(self)
        self.host.copy_runner = lambda work: work()
        self.film = self.vault / "Areas" / "Video" / "NO SIGNAL"
        (self.film / "shots").mkdir(parents=True)
        (self.film / "cut-1.mp4").write_bytes(b"x" * 3000)
        (self.film / "shots" / "s1.png").write_bytes(b"png")
        (self.film / ".DS_Store").write_bytes(b"finder")
        self.dest = "Projects/Portfolio/Input/Sources/NO SIGNAL"

    def ask(self, path="Areas/Video/NO SIGNAL", to=None, caller="agt_main"):
        return self.host.call_tool(caller, "copy_file", {"path": path, "to": to or self.dest, "reason": "The PM reads the film."})

    def entry(self, asked):
        return self.store.tables["thread_entries"][asked["asked"]]

    def desk_lines(self):
        return [e["text"] for e in self.store.tables["thread_entries"].values() if e["thread"] == self.studio.desk_thread()]

    def refused(self, **kw):
        with self.assertRaises(studio_mod.ToolError) as ctx:
            self.ask(**kw)
        return str(ctx.exception)


# -- the card --------------------------------------------------------------------------------------

class TheCard(CopyFixture):
    def test_main_asks_and_the_card_names_source_destination_count_and_size(self):
        asked = self.ask()
        entry = self.entry(asked)
        self.assertEqual(entry["kind"], "decision")
        self.assertEqual(entry["options"], [worlds.COPY_IT, worlds.DONT_COPY])
        for words in ("Areas/Video/NO SIGNAL", self.dest, "Portfolio", "2 files", "2.9 KB", "1 hidden file is left out",
                      "The original stays as it is", "Undo puts the copy in the Trash", "The PM reads the film."):
            self.assertIn(words, entry["text"])
        self.assertFalse((self.vault / self.dest).exists(), "nothing is copied before Robin answers")

    def test_copy_it_copies_and_leaves_the_original_alone(self):
        before = sorted(p.relative_to(self.film).as_posix() for p in self.film.rglob("*"))
        asked = self.ask()
        self.studio.robin_decide(asked["asked"], 0)
        copy = self.vault / self.dest
        self.assertEqual((copy / "cut-1.mp4").read_bytes(), b"x" * 3000)
        self.assertEqual((copy / "shots" / "s1.png").read_bytes(), b"png")
        self.assertFalse((copy / ".DS_Store").exists(), "hidden files are left out, as the card said")
        self.assertEqual(sorted(p.relative_to(self.film).as_posix() for p in self.film.rglob("*")), before)
        op = self.host.robin_state()["file_ops"][0]
        self.assertEqual((op["kind"], op["from"], op["to"]), ("copy", "Areas/Video/NO SIGNAL", self.dest))
        self.assertTrue(any(line.startswith("TAKAMA copied Areas/Video/NO SIGNAL") for line in self.desk_lines()))

    def test_a_single_file_copies_too(self):
        asked = self.ask(path="Areas/Video/NO SIGNAL/cut-1.mp4", to="Projects/Portfolio/Input/cut-1.mp4")
        self.assertNotIn("files,", self.entry(asked)["text"])
        self.studio.robin_decide(asked["asked"], 0)
        self.assertEqual((self.vault / "Projects/Portfolio/Input/cut-1.mp4").read_bytes(), b"x" * 3000)

    def test_nothing_is_copied_when_robin_says_no_or_types_something_else(self):
        asked = self.ask()
        self.studio.robin_decide(asked["asked"], 1)
        self.assertFalse((self.vault / self.dest).exists())
        self.assertEqual(self.store.tables["copy_requests"][asked["asked"]]["status"], "declined")
        with self.assertRaises(studio_mod.Conflict):
            self.studio.robin_decide(asked["asked"], 0)
        self.assertFalse((self.vault / self.dest).exists())

    def test_only_main_has_it_and_a_pm_asks_main(self):
        self.studio.register("agt_pm", name="Portfolio PM", role="pm", world="portfolio", provider="codex", session="p")
        with self.assertRaises(studio_mod.ToolError) as ctx:
            self.ask(caller="agt_pm")
        self.assertIn("Main's", str(ctx.exception))
        tool = next(t for t in takama_mcp.TOOLS if t["name"] == "copy_file")
        self.assertIn("A PM cannot copy: it asks Main", tool["description"])
        self.assertIn("copy_file", host_mod.MAIN_TOOLS)


# -- what is refused -------------------------------------------------------------------------------

class WhatIsRefused(CopyFixture):
    def test_private_and_protected_sources(self):
        for folder, name in (("Me", "Me.md"), ("Inbox", "idea.md"), ("Knowledge", "fact.md")):
            (self.vault / folder).mkdir(exist_ok=True)
            (self.vault / folder / name).write_text("x")
        (self.vault / "AGENTS.md").write_text("x")
        for path in ("Me/Me.md", "Me", "Inbox/idea.md", "Knowledge/fact.md", "AGENTS.md", ".obsidian", "../outside",
                     "Areas/Video/NO SIGNAL/.DS_Store"):
            with self.assertRaises(studio_mod.ToolError, msg=path):
                self.ask(path=path)
        self.assertFalse(self.store.tables.get("copy_requests"), "no card was raised")

    def test_a_source_holding_protected_or_takama_files(self):
        (self.film / "TAKAMA" / "threads").mkdir(parents=True)
        (self.film / "TAKAMA" / "threads" / "room.md").write_text("x")
        self.assertIn("protected or TAKAMA files", self.refused())

    def test_destination_outside_any_open_project(self):
        (self.vault / "Projects" / "Closed").mkdir()
        for to in ("Areas/Video/copy", "Projects/Closed/copy", "Projects/copy", "Operations/TAKAMA Desk/copy",
                   "Projects/Portfolio"):
            with self.assertRaises(studio_mod.ToolError, msg=to):
                self.ask(to=to)
        self.assertIn("is not inside an open project", self.refused(to="Areas/Video/copy"))

    def test_destination_in_the_projects_takama_folder(self):
        for to in ("Projects/Portfolio/TAKAMA/film", "Projects/Portfolio/takama/film", "Projects/Portfolio/TAKAMA"):
            with self.assertRaises(studio_mod.ToolError, msg=to):
                self.ask(to=to)

    def test_an_existing_destination_is_never_overwritten_or_merged(self):
        target = self.vault / self.dest
        target.mkdir(parents=True)
        (target / "keep.md").write_text("mine")
        self.assertIn("something is already at", self.refused())
        self.assertEqual(os.listdir(target), ["keep.md"])

    def test_a_link_inside_the_source_refuses_the_copy(self):
        (self.vault / "Me").mkdir()
        (self.vault / "Me" / "Me.md").write_text("private")
        os.symlink(self.vault / "Me", self.film / "me-link")
        self.assertIn("has a link inside (me-link)", self.refused())
        os.remove(self.film / "me-link")
        os.symlink(self.film, self.vault / "Areas" / "Video" / "shortcut")
        self.assertIn("links", self.refused(path="Areas/Video/shortcut"))

    def test_a_destination_reached_through_a_link(self):
        os.symlink(self.vault / "Areas", self.vault / "Projects" / "Portfolio" / "areas-link")
        self.assertIn("links", self.refused(to="Projects/Portfolio/areas-link/film"))

    def test_too_large(self):
        with mock.patch.object(worlds, "COPY_MAX_FILES", 1):
            self.assertIn("too large to copy", self.refused())

    def test_a_folder_into_itself(self):
        self.studio.add_world("film", self.film, name="Film")
        self.assertIn("inside itself", self.refused(to="Areas/Video/NO SIGNAL/again"))


# -- what an approval covers -----------------------------------------------------------------------

class TheApprovalCoversOnlyWhatTheCardNamed(CopyFixture):
    def test_approval_for_a_to_b_is_never_a_to_c(self):
        to_b = self.ask()
        to_c = self.ask(to="Projects/Portfolio/Elsewhere/NO SIGNAL")
        self.studio.robin_decide(to_b["asked"], 0)
        self.assertTrue((self.vault / self.dest).exists())
        self.assertFalse((self.vault / "Projects/Portfolio/Elsewhere").exists(), "C waits on its own card")
        self.assertEqual(self.store.tables["copy_requests"][to_c["asked"]]["status"], "asked")

    def test_a_source_changed_after_the_card_is_refused(self):
        asked = self.ask()
        (self.film / "cut-2.mp4").write_bytes(b"new")
        self.studio.robin_decide(asked["asked"], 0)
        self.assertFalse((self.vault / self.dest).exists())
        self.assertEqual(self.store.tables["copy_requests"][asked["asked"]]["status"], "refused")
        self.assertTrue(any("changed since Robin approved the copy" in line for line in self.desk_lines()))

    def test_a_destination_taken_after_the_card_is_refused(self):
        asked = self.ask()
        (self.vault / self.dest).mkdir(parents=True)
        self.studio.robin_decide(asked["asked"], 0)
        self.assertEqual(os.listdir(self.vault / self.dest), [])
        self.assertTrue(any("Nothing was copied: something is already at" in line for line in self.desk_lines()))

    def test_a_project_closed_after_the_card_is_refused(self):
        asked = self.ask()
        self.host.close_world("portfolio")
        self.studio.robin_decide(asked["asked"], 0)
        self.assertFalse((self.vault / self.dest).exists())

    def test_a_card_main_did_not_raise_copies_nothing(self):
        entry = self.studio.request_decision("agt_main", "Copy something?", [worlds.COPY_IT, worlds.DONT_COPY])
        self.studio.robin_decide(entry["id"], 0)
        self.assertFalse((self.vault / self.dest).exists())


# -- undo ------------------------------------------------------------------------------------------

class UndoingACopy(CopyFixture):
    def copied(self):
        asked = self.ask()
        self.studio.robin_decide(asked["asked"], 0)
        return self.host.robin_state()["file_ops"][0]["id"]

    def test_undo_puts_only_the_copy_in_the_trash(self):
        op = self.copied()
        self.host.robin_studio("file_undo", {"op": op})
        self.assertFalse((self.vault / self.dest).exists())
        self.assertTrue((self.film / "cut-1.mp4").exists() and (self.film / "shots" / "s1.png").exists())
        trashed = list(Path(self.trash.name).glob("TAKAMA */NO SIGNAL"))
        self.assertEqual(len(trashed), 1)
        self.assertTrue((trashed[0] / "cut-1.mp4").exists())
        self.assertEqual(self.host.robin_state()["file_ops"], [])

    def test_undo_leaves_something_else_that_took_the_copys_place(self):
        op = self.copied()
        os.rename(self.vault / self.dest, self.vault / "Projects/Portfolio/moved")
        (self.vault / self.dest).mkdir()
        with self.assertRaises(studio_mod.Conflict):
            self.host.robin_studio("file_undo", {"op": op})
        self.assertTrue((self.vault / self.dest).is_dir())

    def test_a_move_keeps_its_own_rules(self):
        for path, to in (("Projects/Portfolio", "Areas/Portfolio"), ("Areas/Video/NO SIGNAL", "Projects/Portfolio/TAKAMA/x")):
            with self.assertRaises(studio_mod.ToolError, msg=path):
                self.main("move_file", path=path, to=to)
        self.assertTrue((self.vault / "Projects/Portfolio").is_dir() and self.film.is_dir())


# -- Show in Finder --------------------------------------------------------------------------------

class ShowInFinder(test_worlds.Fixture):
    def setUp(self):
        test_worlds.Fixture.setUp(self)
        self.calls = []
        self.host.reveal_opener = self.calls.append

    def reveal(self, path):
        return self.host.robin_studio("reveal", {"path": path})

    def test_a_file_and_a_folder_are_revealed_with_an_argument_list(self):
        self.assertEqual(self.reveal("Projects/Tidewater/The Far Shore/WIP/cut-3.mp4")["revealed"],
                         "Projects/Tidewater/The Far Shore/WIP/cut-3.mp4")
        self.reveal("Projects/Tidewater/It's Late")
        real = Path(os.path.realpath(self.vault))
        self.assertEqual(self.calls, [["/usr/bin/open", "-R", str(real / "Projects/Tidewater/The Far Shore/WIP/cut-3.mp4")],
                                      ["/usr/bin/open", "-R", str(real / "Projects/Tidewater/It's Late")]])

    def test_refusals(self):
        (self.vault / "Knowledge").mkdir()
        (self.vault / "Knowledge" / "fact.md").write_text("x")
        os.symlink(self.tidewater / "The Far Shore", self.tidewater / "shortcut")
        for path in ("Knowledge/fact.md", ".obsidian", "../outside", "/etc/hosts", "Projects/missing.md",
                     "Projects/Tidewater/shortcut", "Projects/Tidewater/shortcut/WIP/cut-3.mp4", "", None):
            with self.assertRaises(Exception, msg=str(path)):
                self.reveal(path)
        self.assertEqual(self.calls, [])

    def test_no_seat_has_it(self):
        self.assertNotIn("reveal", host_mod.TOOLS)
        self.assertNotIn("reveal", [t["name"] for t in takama_mcp.TOOLS])
        with self.assertRaises(studio_mod.ToolError):
            self.host.call_tool("agt_main", "reveal", {"path": "Projects"})
        self.assertIn("reveal", host_mod.OWNER_STUDIO_ACTIONS)

    def test_the_default_opener_never_uses_a_shell(self):
        with mock.patch.object(reveal_mod.subprocess, "run") as run:
            reveal_mod._run(["/usr/bin/open", "-R", "/x"])
        args, kwargs = run.call_args
        self.assertIsInstance(args[0], list)
        self.assertFalse(kwargs.get("shell"))


# -- reports and starter rules ---------------------------------------------------------------------

class ReportRead(test_worlds.Fixture):
    def test_it_is_passed_through(self):
        seen = []
        with mock.patch.object(owner_api, "mark_report_read", lambda s, body: seen.append(body) or {"read": True}):
            self.assertEqual(self.host.robin_studio("report_read", {"entry": "evt_1"}), {"read": True})
        self.assertEqual(seen, [{"entry": "evt_1"}])


class StarterStanding(test_worlds.Fixture):
    def test_main_starts_with_a_starter_robin_can_edit_and_it_is_never_replaced(self):
        standing = self.vault / studio_mod.STANDING
        self.assertFalse(standing.exists())
        self.host._seed_standing()
        text = standing.read_text()
        for words in ("Starter written by TAKAMA", "Robin can edit", "chat first and concise",
                      "Ask Robin before any spending, publishing, or anything that leaves this Mac", "Privacy by default"):
            self.assertIn(words, text)
        standing.write_text("# mine\n")
        self.host._seed_standing()
        self.assertEqual(standing.read_text(), "# mine\n")

    def test_an_approved_rule_follows_the_starter(self):
        self.host._seed_standing()
        entry = self.host.call_tool("agt_main", "remember", {"rule": "Answer in bullet points."})
        self.studio.robin_decide(entry["id"], studio_mod.SAVE_RULE)
        text = (self.vault / studio_mod.STANDING).read_text()
        self.assertLess(text.index("Privacy by default"), text.index("Answer in bullet points."))


# -- tool server retries ---------------------------------------------------------------------------

class FakeResponse:
    def __init__(self, body=b'{"result": 1}'):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.body


class ToolServerRetries(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = takama_mcp.LOG["path"]
        takama_mcp.LOG["path"] = os.path.join(self.tmp.name, "takama_mcp.log")

    def tearDown(self):
        takama_mcp.LOG["path"] = self.saved
        self.tmp.cleanup()

    def test_a_refused_connection_is_tried_again_and_logged_without_secrets(self):
        attempts, sleeps = [], []

        def opener(request, timeout):
            attempts.append(request.full_url)
            if len(attempts) < 3:
                raise urllib.error.URLError(ConnectionRefusedError(61, "refused"))
            return FakeResponse()

        reply = takama_mcp.call_host("post", {"text": "secret words"}, url="http://127.0.0.1:1", token="tok-SECRET",
                                     opener=opener, sleep=sleeps.append)
        self.assertEqual(reply, {"result": 1})
        self.assertEqual((len(attempts), sleeps), (3, [0.5, 1.0]))
        log = Path(takama_mcp.LOG["path"]).read_text()
        self.assertIn("tool post: ConnectionRefusedError on attempt 1, retrying", log)
        self.assertIn("reachable again", log)
        self.assertNotIn("SECRET", log)
        self.assertNotIn("secret words", log)

    def test_it_gives_up_after_a_few_tries(self):
        sleeps = []

        def opener(request, timeout):
            raise urllib.error.URLError(ConnectionRefusedError(61, "refused"))

        reply = takama_mcp.call_host("read", {}, url="http://127.0.0.1:1", token="t", opener=opener, sleep=sleeps.append)
        self.assertEqual(reply, {"error": "TAKAMA host is not reachable"})
        self.assertEqual(sleeps, list(takama_mcp.RETRY_DELAYS))
        self.assertIn("gave up", Path(takama_mcp.LOG["path"]).read_text())

    def test_a_call_that_may_have_reached_the_host_is_never_repeated(self):
        attempts = []

        def opener(request, timeout):
            attempts.append(1)
            raise TimeoutError("timed out")

        reply = takama_mcp.call_host("post", {}, url="http://127.0.0.1:1", token="t", opener=opener, sleep=lambda s: None)
        self.assertEqual((reply, len(attempts)), ({"error": "TAKAMA host is not reachable"}, 1))

    def test_notice_polling_logs_an_outage_once(self):
        stop, calls = threading.Event(), []

        def request(method, path, body=None):
            calls.append(path)
            if len(calls) <= 3:
                raise urllib.error.URLError(ConnectionRefusedError(61, "refused"))
            stop.set()
            return {"notices": []}

        takama_mcp.poll_notices(io.StringIO(), request=request, stop=stop, sleep=lambda s: None)
        log = Path(takama_mcp.LOG["path"]).read_text().splitlines()
        self.assertEqual(sum("retrying every 2 s" in line for line in log), 1)
        self.assertIn("notices: host reachable again", log[-1])


# -- the report shape ------------------------------------------------------------------------------

class ReportShape(unittest.TestCase):
    def test_one_report_shape_in_all_three_places_and_short(self):
        text = takama_mcp.REPORT_FORMAT
        self.assertIn(text, launch.BRIEF)
        self.assertIn(text, host_mod.MAIN_TASK)
        report = next(t for t in takama_mcp.TOOLS if t["name"] == "report")
        self.assertIn(text, report["description"])
        self.assertLessEqual(len(text.split()), 120)
        for words in ("first two lines", "at most seven bullets", "What I need from you", "Nothing needed",
                      "<details><summary>", "</details>", "table", "backticks", "```mermaid", "observed", "inferred"):
            self.assertIn(words, text)
        self.assertIn(text, host_mod.MAIN_TASK.format(desk="evt_x"))


if __name__ == "__main__":
    unittest.main()
