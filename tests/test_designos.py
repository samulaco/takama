"""Main's view of all of TAKAMA OS (designos.py): every project, how old things are, and never a private folder. Also the
clean-ups the vault's own state script calls due, on Main's list, on the page's and as a task for a project's lead."""
import json
import shutil
import tempfile
import threading
import time
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import host as host_mod
from work import designos
from server import host_http
from server import owner_api
from host_case import HostCase

STUDIO = SimpleNamespace(store=SimpleNamespace(tables={}))
STEPS = "Operations/Project checkpoint clean-up.md"
REAL_CHECK = next((folder / designos.CHECK for folder in list(Path(designos.__file__).resolve().parents)[2:]
                   if (folder / designos.CHECK).is_file()), None)   # there when this code sits in its vault


def report(*rows, steps=STEPS):
    """What the state script prints: one row for each (folder, due, checkpoint)."""
    return {"today": "2026-12-28", "cleanup_steps": steps, "projects": [
        {"name": folder.rsplit("/", 1)[-1], "folder": folder, "cleanup_due": due,
         "checkpoint": {"date": mark[0], "kind": mark[1]} if mark else None} for folder, due, mark in rows]}


def put(vault, rel, text):
    path = Path(vault) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def script(vault, answer, code=0):
    """A state script in ``vault`` that prints ``answer`` and ends with ``code``."""
    put(vault, designos.CHECK, "import sys\nsys.stdout.write(" + repr(answer) + ")\nsys.exit(" + str(code) + ")\n")


class Overview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.vault = Path(tmp.name)
        self.put("Projects/Lanterns/Lanterns.md", "---\nstatus: Active\nupdated: 2026-01-02\nsummary: A short film.\n---\n"
                 "# Lanterns\n\n## Next Action\n\n> **Next:** Pick a [[Look|lamp]] with [Ana](x.md).\n\nLater words.\n\n## Files\n")
        self.put("Projects/Old/Old.md", "---\nstatus: Complete\n---\n")
        self.put("Operations/Now.md", "---\nupdated: 2026-01-01\nsummary: What matters.\n---\n")
        self.put("Areas/Career/plan.md", "SECRET deadline")
        self.put("Inbox/Inbox.md", "SECRET")
        self.put(designos.CLAIMS, "| Since | Agent | Paths | Task | End |\n|---|---|---|---|---|\n"
                 "| 2026-01-03 | Ana's agent | `Projects/Lanterns/**` | Cutting some scenes | today |\n"
                 "| 2026-01-03 | CV agent | `Areas/Career/CV/**` | Writing the CV | today |\n")

    def put(self, rel, text):
        path = self.vault / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_it_says_where_each_project_stands_and_what_is_next(self):
        seen = designos.overview(STUDIO, self.vault, now=time.time() + 3 * 86400)
        self.assertEqual([p["name"] for p in seen["projects"]], ["Lanterns"])
        self.assertEqual(seen["projects"][0]["next"], "Pick a lamp with Ana.")
        self.assertEqual(seen["projects"][0]["files_changed"], "3 days ago")
        self.assertEqual(seen["finished_projects"], ["Old"])
        self.assertEqual(seen["priorities_note"]["updated"], "2026-01-01")

    def test_private_folders_are_named_and_never_opened(self):
        seen = designos.overview(STUDIO, self.vault)
        self.assertIn("Areas/Career", seen["closed_to_you"])
        self.assertNotIn("SECRET", json.dumps(seen))
        self.assertEqual([c["doing"] for c in seen["working_now"]], ["Cutting some scenes"])

    def test_it_is_main_s_tool_and_its_brief_says_when_to_use_it(self):
        self.assertIn("designos", host_mod.MAIN_TOOLS)
        self.assertIn("start from the designos tool", host_mod.MAIN_TASK)


class Cleanups(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.vault = Path(tmp.name) / "vault"
        self.vault.mkdir()
        self.lanterns = report(("Projects/Lanterns", True, ("2026-12-27", "handoff")),
                               ("Projects/Old", True, ("2026-12-26", "marked Complete")),
                               ("Projects/Tidy", False, ("2026-12-20", "handoff")), ("Projects/New", False, None))

    def due(self, answer=None, code=0, **how):
        script(self.vault, json.dumps(self.lanterns if answer is None else answer), code)
        return designos.cleanups(STUDIO, self.vault, wait=True, **how)

    def test_the_script_s_answer_becomes_one_entry_for_each_project_that_is_due(self):
        self.assertEqual(self.due(), {
            "Projects/Lanterns": {"since": "2026-12-27", "after": "handoff", "steps": STEPS},
            "Projects/Old": {"since": "2026-12-26", "after": "marked Complete", "steps": STEPS}})

    def test_a_missing_failing_or_strange_script_shows_nothing(self):
        self.assertEqual(designos.cleanups(STUDIO, self.vault, wait=True), {})
        for answer, code in ((self.lanterns, 1), ("not json", 0), ([1, 2], 0), ({"projects": "many"}, 0)):
            self.vault = self.vault / "next"
            script(self.vault, answer if isinstance(answer, str) else json.dumps(answer), code)
            self.assertEqual(designos.cleanups(STUDIO, self.vault, wait=True), {}, answer)
        odd = report(("Projects/A", "yes", ("2026-12-27", "handoff")), ("Projects/B", True, ("yesterday", "handoff")),
                     ("Projects/C", True, None), ("Projects/D", True, ("2026-12-27", 7)))
        odd["projects"] += ["a row", {"folder": 3, "cleanup_due": True, "checkpoint": {"date": "2026-12-27", "kind": "x"}}]
        self.vault = self.vault / "odd"
        self.assertEqual(self.due(odd), {})

    def test_a_script_that_takes_too_long_is_given_up(self):
        put(self.vault, designos.CHECK, "import time\ntime.sleep(30)\n")
        self.addCleanup(setattr, designos, "CHECK_WAIT", designos.CHECK_WAIT)
        designos.CHECK_WAIT = 0.2
        self.assertEqual(designos.cleanups(STUDIO, self.vault, wait=True), {})

    def test_it_is_never_run_from_a_folder_given_to_an_agent_or_through_a_link(self):
        ran = []
        script(self.vault, json.dumps(self.lanterns))
        for grant in ("Operations", "Operations/Scripts", designos.CHECK, ""):
            studio = SimpleNamespace(store=SimpleNamespace(tables={"agents": {"a": {"grant": ["Projects/Lanterns", grant]}}}))
            self.vault = self.vault / "v"
            script(self.vault, json.dumps(self.lanterns))
            self.assertEqual(designos.cleanups(studio, self.vault, wait=True, run=ran.append), {}, grant)
        self.assertEqual(ran, [])
        elsewhere = SimpleNamespace(store=SimpleNamespace(tables={"agents": {"a": {"grant": ["Projects/Lanterns"]}, "b": {}}}))
        self.vault = self.vault / "free"
        script(self.vault, json.dumps(self.lanterns))
        self.assertEqual(len(designos.cleanups(elsewhere, self.vault, wait=True)), 2)
        linked = self.vault / "linked"
        (linked / "Operations").mkdir(parents=True)
        (linked / "Operations" / "Scripts").symlink_to(self.vault / "Operations" / "Scripts")
        self.assertEqual(designos.cleanups(STUDIO, linked, wait=True), {})

    def test_a_reading_is_kept_for_a_while_and_then_made_again(self):
        runs = []

        def run(vault):
            runs.append(vault)
            return self.lanterns

        script(self.vault, "")
        for now, wanted in ((1000, 1), (1000 + designos.CHECK_AGE - 1, 1), (1000 + designos.CHECK_AGE, 2)):
            self.assertEqual(len(designos.cleanups(STUDIO, self.vault, now=now, wait=True, run=run)), 2)
            self.assertEqual(len(runs), wanted, now)

    def test_without_waiting_the_last_reading_comes_back_while_a_new_one_is_made(self):
        go, answers = threading.Event(), [self.lanterns, report(("Projects/Lanterns", True, ("2026-12-27", "handoff")))]

        def run(vault):
            go.wait(5)
            return answers.pop(0)

        script(self.vault, "")
        self.assertEqual(designos.cleanups(STUDIO, self.vault, now=1000, run=run), {})
        self.assertEqual(designos.cleanups(STUDIO, self.vault, now=1001, run=run), {})
        go.set()
        deadline = time.monotonic() + 5
        while designos._kept["busy"] and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(len(designos.cleanups(STUDIO, self.vault, now=1002, run=run)), 2)
        later = 1000 + designos.CHECK_AGE
        go.clear()
        self.assertEqual(len(designos.cleanups(STUDIO, self.vault, now=later, run=run)), 2)
        go.set()
        while designos._kept["busy"] and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(list(designos.cleanups(STUDIO, self.vault, now=later + 1, run=run)), ["Projects/Lanterns"])

    def test_one_project_s_clean_up_is_found_by_its_folder_however_it_is_spelled(self):
        self.due(report(("Projects/Cafe\u0301", True, ("2026-12-27", "handoff"))))
        (self.vault / "Projects" / "Caf\u00e9").mkdir(parents=True)
        for folder in ("Projects/Caf\u00e9", str(self.vault / "Projects" / "Cafe\u0301")):
            self.assertEqual(designos.cleanup_of(STUDIO, self.vault, folder)["since"], "2026-12-27", folder)
        for folder in ("Projects/Other", "..", "", "/etc"):
            self.assertIsNone(designos.cleanup_of(STUDIO, self.vault, folder), folder)

    def test_main_s_list_marks_the_project_and_keeps_a_finished_one_that_is_due(self):
        put(self.vault, "Projects/Lanterns/Lanterns.md", "---\nstatus: Active\n---\n")
        put(self.vault, "Projects/Old/Old.md", "---\nstatus: Complete\n---\n")
        put(self.vault, "Projects/Done/Done.md", "---\nstatus: Complete\n---\n")
        script(self.vault, json.dumps(self.lanterns))
        seen = designos.overview(STUDIO, self.vault)
        marks = {p["name"]: p.get("cleanup_due") for p in seen["projects"]}
        self.assertEqual(marks, {"Lanterns": {"since": "2026-12-27", "after": "handoff"},
                                 "Old": {"since": "2026-12-26", "after": "marked Complete"}})
        self.assertEqual(seen["finished_projects"], ["Done"])
        self.assertIn("Handing it to the project's lead is Robin's to do", seen["say"])

    def test_the_task_gives_the_lead_the_steps_as_the_note_reads_now(self):
        put(self.vault, STEPS, "---\nstatus: draft\n---\n# Clean-up\n\n1. Read the front door.\n")
        due = self.due()["Projects/Old"]
        task = designos.cleanup_task(self.vault, due)
        self.assertTrue(task.startswith("Please clean up this project's folder. It was marked Complete on " + due["since"]))
        self.assertIn("`" + STEPS + "`", task)
        self.assertIn("Do not delete or move any file. Put those on your list for me", task)
        self.assertTrue(task.endswith("# Clean-up\n\n1. Read the front door."))
        self.assertNotIn("status: draft", task)
        put(self.vault, STEPS, "2. One Next Action.\n" + "x" * designos.STEPS_MAX)
        again = designos.cleanup_task(self.vault, {**due, "after": "handoff"})
        self.assertIn("A handoff was written on " + due["since"], again)
        self.assertIn("2. One Next Action.", again)
        self.assertTrue(again.endswith("this is where it was cut.)"))

    def test_no_task_when_the_steps_are_private_outside_the_vault_or_missing(self):
        put(self.vault, "Inbox/steps.md", "SECRET")
        put(self.vault.parent, "outside.md", "SECRET")
        put(self.vault, "Operations/steps.txt", "not a note")
        due = {"since": "2026-12-27", "after": "handoff"}
        outside = str(self.vault.parent / "outside.md")
        for steps in ("Inbox/steps.md", "../outside.md", outside, "Operations/steps.txt", "Operations/None.md", "", None):
            self.assertIsNone(designos.cleanup_task(self.vault, {**due, "steps": steps}), steps)

    @unittest.skipUnless(REAL_CHECK, "the vault's state script is not beside this code")
    def test_the_vault_s_real_script_and_this_reader_agree(self):
        today = date.today().isoformat()
        put(self.vault, "Projects/Lanterns/Lanterns.md", "---\ntype: project\nstatus: Active\nupdated: " + today + "\n---\n")
        put(self.vault, "Projects/Lanterns/Handoffs/" + today + " - Handoff.md", "x")
        put(self.vault, "Projects/Tidy/Tidy.md", "---\ntype: project\nstatus: Active\nupdated: " + today + "\n---\n")
        (self.vault / "Operations" / "Scripts").mkdir(parents=True)
        shutil.copy(REAL_CHECK, self.vault / designos.CHECK)
        due = designos.cleanups(STUDIO, self.vault, wait=True)
        self.assertEqual(due, {"Projects/Lanterns": {"since": today, "after": "handoff", "steps": STEPS}})


class OnThePage(HostCase):
    """The page's state marks a project that is due, and one read gives the words for its lead. Nothing is sent."""

    def make_vault(self):
        super().make_vault()
        script(self.vault, json.dumps(report(("Projects/Portfolio", True, ("2026-12-27", "handoff")))))
        put(self.vault, STEPS, "1. Read the front door.\n")

    def test_the_state_marks_the_project_once_the_script_has_been_read(self):
        self.assertTrue(self.settle(lambda: self.host.robin_state()["worlds"][0]["cleanup"]))
        world = self.host.robin_state()["worlds"][0]
        self.assertEqual((world["id"], world["cleanup"]), ("portfolio", {"since": "2026-12-27", "after": "handoff"}))

    def test_one_read_gives_the_task_and_sends_nothing(self):
        before = dict(self.store.tables.get("entries", {}))
        seen = host_http.READS["cleanup"](self.host, lambda name, default=None: "portfolio")
        self.assertEqual((seen["world"], seen["due"], seen["steps"]),
                         ("portfolio", {"since": "2026-12-27", "after": "handoff"}, STEPS))
        self.assertIn("1. Read the front door.", seen["task"])
        self.assertEqual(self.store.tables.get("entries", {}), before)
        self.assertEqual(self.codex.specs, [])
        for world in ("desk", "nowhere", None):
            with self.assertRaises(Exception) as caught:
                owner_api.cleanup_view(self.studio, world)
            self.assertIn("unknown project", str(caught.exception))

    def test_a_project_that_is_not_due_has_no_mark_and_no_task(self):
        script(self.vault, json.dumps(report(("Projects/Portfolio", False, ("2026-12-01", "handoff")))))
        self.assertEqual(owner_api.cleanup_view(self.studio, "portfolio"),
                         {"world": "portfolio", "due": None, "steps": None, "task": None})
        self.assertIsNone(self.host.robin_state()["worlds"][0]["cleanup"])


if __name__ == "__main__":
    unittest.main()
