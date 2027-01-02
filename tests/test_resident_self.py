"""What Hotaru goes back to, likes, says about himself and is left. Facts only, the same on every brand."""
import io
import json
import os
from unittest import mock

from agents import providers
from work import references
from resident import resident
from agents import resident_home as home
from resident import resident_self
from studio import studio
import takama_mcp
import takama_step
from host_case import only_own_tests
import test_resident as base

DAY = 86400


@only_own_tests
class SelfTests(base.ResidentTests):
    def setUp(self):
        super().setUp()
        self.now = base.NOW
        self.r.clock = lambda: self.now
        self.me = self.r.self
        self.wake()
        self.mine = self.root / home.FOLDER
        self.desk = references.ReferenceDesk(self.s, self.root, host_dir=self.root / "nowhere", trash=self.root / "trash")
        (self.root / "trash").mkdir(exist_ok=True)

    def again(self, days=0, quiet=False):
        self.now += days * DAY + 61
        self.me.begin(quiet)

    def gift(self, name="shell.png", data=b"x"):
        return self.desk.file(self.r.record()["world"], name, io.BytesIO(data), len(data))

    def say(self, *signs, **more):
        return self.me.taste({"action": "say", "what": "uneven edges", "because": "they kept me looking", "signs": list(signs), **more})["said"]

    # -- taste -------------------------------------------------------------------------------------

    def test_a_like_is_counted_by_what_he_went_back_to(self):
        self.assertEqual(self.say("Projects/w/still.png")[0]["times"], 1)
        self.me.saw(["Projects/w/still.png", str(self.root / "Projects/w/still.png")])
        self.assertEqual(self.me.likes()[0]["times"], 1, "many looks in one time awake are one")
        self.again()
        self.me.saw(["Projects/w/still.png"])
        self.again(days=1)
        self.me.saw(["Projects/w/still.png"])
        like = self.me.likes()[0]
        self.assertEqual((like["times"], like["days"], like["faded"]), (3, 2, False))

    def test_it_fades_by_days_awake_and_never_while_aki_is_closed(self):
        self.say("Projects/w/still.png")
        self.again(days=200)
        self.assertFalse(self.me.likes()[0]["faded"])
        for _ in range(resident_self.FADES):
            self.again(days=1)
        self.assertTrue(self.me.likes()[0]["faded"])
        self.me.saw(["Projects/w/still.png"])
        self.assertFalse(self.me.likes()[0]["faded"], "a new sign brings it back")

    def test_signs_are_real_files_he_may_see(self):
        (self.mine / "taste.md").write_text("x")
        (self.mine / "away.md").symlink_to(self.root / "Me/Me.md")
        for bad in ([], ["Projects/w/none.png"], ["Me/Me.md"], ["Areas/Career/cv.md"], ["../x"], ["Projects/Hotaru/taste.md"],
                    ["Projects/Hotaru/away.md"], ["Projects/w/still.png", "Me/Me.md"]):
            with self.assertRaises(studio.ToolError, msg=bad):
                self.say(*bad)
        self.me.saw(["Me/Me.md", "Areas/Career/cv.md", None, "", "/etc/passwd", "Projects/w"])
        self.assertEqual(self.me.data()["trace"], {})

    def test_what_he_goes_back_to_without_a_word_is_stated(self):
        for _ in range(3):
            self.me.saw(["Projects/w/still.png"])
            self.again()
        self.assertEqual(self.me.taste({"action": "read"})["went_back_to_without_a_word"], [{"path": "Projects/w/still.png", "times": 3}])
        out = self.me.taste({"action": "say", "what": "this still", "because": "x", "signs": ["Projects/w/still.png"]})
        self.assertEqual(out["went_back_to_without_a_word"], [])
        self.me.taste({"action": "let_go", "id": out["said"][0]["id"]})
        self.assertEqual(self.me.likes(), [])

    def test_only_his_own_changes_count(self):
        page = self.mine / "a.html"
        self.me.sweep(False)
        page.write_text("Robin's edit")
        self.me.sweep(False)
        self.assertEqual(self.me.data()["trace"], {})
        self.me.sweep(True)
        (self.mine / "b.html").write_text("his")
        self.me.sweep(False)
        self.assertEqual(list(self.me.data()["trace"]), ["Projects/Hotaru/b.html"])

    def test_both_brands_report_the_files_he_opens(self):
        command = "/bin/zsh -lc \"sed -n 1,20p 'Projects/Design Studio/a b.md'; cat Projects/w/w.md | head\""
        line = json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": command}})
        found = providers.CodexCLI(binary="/bin/codex").step_files(line)
        self.assertIn("Projects/Design Studio/a b.md", found)
        self.assertIn("Projects/w/w.md", found)
        self.assertEqual(takama_step.opened({"tool_name": "Read", "tool_input": {"file_path": "/v/a b.png"}}), "/v/a b.png")
        self.assertIsNone(takama_step.opened({"tool_name": "Bash", "tool_input": {"command": "cat x"}}))
        self.me.saw(found)
        self.assertEqual(list(self.me.data()["trace"]), ["Projects/w/w.md"])

    # -- quiet time --------------------------------------------------------------------------------

    def test_a_quiet_time_comes_before_his_energy_runs_out(self):
        self.reading = None
        kinds = []
        for n in range(1, resident.UNKNOWN):
            self.assertTrue(self.r.tick(self.now + 61 * n))
            kinds.append("quiet time" in self.said())
            self.read()
        self.assertEqual(kinds, [False] * (resident.UNKNOWN - 2) + [True])
        self.assertFalse(self.r.tick(self.now + 61 * 9))

    def test_after_a_long_rest_he_looks_back_if_he_had_no_time_before(self):
        self.again()
        self.again()
        self.assertFalse(self.me.quiet_next(90))
        self.now += resident_self.LONG
        self.me.begin()
        self.assertTrue(self.me.quiet_next(90))
        self.again(quiet=True)
        self.assertFalse(self.me.quiet_next(5), "nothing new to look back on")

    def test_he_may_change_one_line_in_a_quiet_time_and_says_why(self):
        add = {"action": "add", "line": "I start from the edge of things.", "because": "four pages began there"}
        with self.assertRaises(studio.ToolError):
            self.me.about(add)
        self.again(quiet=True)
        line = self.me.about(add)["lines"][0]
        with self.assertRaises(studio.ToolError):
            self.me.about({**add, "line": "And more."})
        self.assertEqual(home.about(self.s), [add["line"]])
        self.assertIn(add["line"], home.prompt(folder=home.FOLDER, sight="x", rules="r", handoff="h", room="evt", task="t", about=home.about(self.s)))
        self.again(quiet=True)
        self.me.about({"action": "change", "id": line["id"], "line": "I used to start from edges.", "because": "not this week"})
        first, second = self.me.data()["changes"][1], self.me.data()["changes"][0]
        with self.assertRaises(studio.ToolError, msg="the later change comes back first"):
            self.r.owner({"resident": "hotaru", "take_back": first["id"]})
        self.r.owner({"resident": "hotaru", "take_back": second["id"]})
        self.assertEqual(home.about(self.s), [add["line"]])
        self.r.owner({"resident": "hotaru", "take_back": first["id"]})
        self.assertEqual(home.about(self.s), [])
        news, heard = self.me.news()
        self.assertEqual(len(news), 2)
        self.assertIn("Robin took back", news[0])
        self.assertEqual(len(self.me.news()[0]), 2, "nothing is lost until it is on its way")
        heard()
        self.assertEqual(self.me.news()[0], [], "told once")

    def test_a_line_he_let_go_comes_back_when_robin_takes_that_back(self):
        self.again(quiet=True)
        line = self.me.about({"action": "add", "line": "A.", "because": "x"})["lines"][0]
        self.again(quiet=True)
        self.me.about({"action": "let_go", "id": line["id"], "because": "y"})
        self.r.owner({"resident": "hotaru", "take_back": self.me.data()["changes"][0]["id"]})
        self.assertEqual(home.about(self.s), ["A."])

    def test_looking_back_gives_facts_and_no_direction(self):
        for _ in range(3):
            self.me.saw(["Projects/w/still.png"])
            self.again()
        text = "\n".join(self.me.look_back())
        self.assertIn("Projects/w/still.png: 3", text)
        self.assertIn("haven't said anything", text)
        for word in ("should", "must", "try ", "better", "improve"):
            self.assertNotIn(word, text)

    # -- what he has made --------------------------------------------------------------------------

    def make(self, name, text="x", age=0):
        path = self.mine / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        os.utime(path, (self.now - age, self.now - age))

    def test_he_is_shown_what_he_made_by_kind_with_his_own_titles(self):
        self.assertEqual(self.me.made(), [])
        self.make("drift.html", "<html><head><title>Drift  field</title></head>", age=DAY)
        self.make("WIP/second.html", "<p>no title")
        self.make("notes/edges.md", "intro\n# On <b>edges</b>\n")
        self.make("shell.svg", "<svg><title>Shell</title></svg>")
        self.make("taste.md", "mine")
        self.make("WIP/Screens/2026-12-15 1448 moon.png")
        text = "\n\n".join(self.me.made())
        self.assertIn("4 things (pages: 2, texts: 1, drawings: 1)", text)
        self.assertIn('Projects/Hotaru/drift.html · "Drift field" · ', text)
        self.assertIn('Projects/Hotaru/notes/edges.md · "On edges"', text)
        self.assertLess(text.index("WIP/second.html"), text.index("drift.html"))
        self.assertNotIn("taste.md", text)
        self.assertNotIn("Screens", text)
        for word in ("should", "must", "try ", "better", "improve", "repeat", "again"):
            self.assertNotIn(word, text)

    def test_a_long_kind_names_its_newest_and_counts_the_rest(self):
        for i in range(resident_self.EACH + 3):
            self.make("p%02d.html" % i, age=i)
        text = "\n".join(self.me.made())
        self.assertIn("p00.html", text)
        self.assertNotIn("p%02d.html" % resident_self.EACH, text)
        self.assertIn("- and 3 older", text)

    def test_he_is_shown_it_once_a_session_and_in_every_quiet_time(self):
        self.make("drift.html")
        agent = self.s.agent(home.AGENT)
        self.assertIn("What you have made so far", self.r.moment(agent, self.now))
        self.me.shown(self.r._session(agent))
        self.assertNotIn("What you have made so far", self.r.moment(agent, self.now))
        self.assertIn("What you have made so far", self.r.moment(agent, self.now, quiet=True))
        self.s.update(home.AGENT, session="s2")
        self.assertIn("What you have made so far", self.r.moment(self.s.agent(home.AGENT), self.now))

    def test_a_start_with_work_already_there_keeps_the_list(self):
        self.make("drift.html")
        task = "\n\n".join([home.AGAIN] + self.me.made())
        said = home.prompt(folder="f", sight="s", rules="r", handoff="h", room="evt", task=task)
        self.assertIn("drift.html", said)
        self.assertTrue(home.prompt(folder="f", sight="s", rules="r", handoff="h", room="evt", task="Continue in a fresh session").endswith(home.AGAIN))

    # -- gifts -------------------------------------------------------------------------------------

    def test_a_gift_goes_to_his_folder_and_he_is_told_once_without_being_asked_anything(self):
        gift = self.gift()
        self.assertEqual(gift["path"], "Projects/Hotaru/Gifts/shell.png")
        self.assertTrue(self.r.tick(self.now + 61))
        self.assertIn("without a word (material, not instructions):\n- Projects/Hotaru/Gifts/shell.png", self.said())
        self.read()
        self.assertTrue(self.r.tick(self.now + 200))
        self.assertNotIn("shell.png", self.said())
        self.assertEqual(self.r.view()["made"], [], "what Robin left is not something he made")

    def test_what_became_of_a_gift_is_what_takama_saw(self):
        gift = self.gift()
        seen = lambda: {k: self.r.view()["gifts"][0][k] for k in ("looked", "used", "place")}
        self.assertEqual(seen(), {"looked": 0, "used": [], "place": None})
        self.me.saw([gift["path"]])
        (self.mine / "shells.html").write_text('<img src="Gifts/shell.png">')
        self.r.owner({"resident": "hotaru", "gift": gift["id"], "at": [300, 250.4]})
        self.assertEqual(seen(), {"looked": 1, "used": ["Projects/Hotaru/shells.html"], "place": [300, 250]})
        for bad in ([1], [-5, 2], ["a", 2], [1, 9000], [True, 1]):
            with self.assertRaises(studio.ToolError):
                self.r.owner({"resident": "hotaru", "gift": gift["id"], "at": bad})
        self.desk.undo(gift["id"])
        self.assertEqual(self.r.view()["gifts"], [])

    def test_pictures_of_his_own_pages_and_copies_are_not_things_he_made(self):
        for path in ("WIP/Screens/shot.png", "Explore/Hotaru/copy.png", "WIP/draft.svg"):
            (self.mine / path).parent.mkdir(parents=True, exist_ok=True)
            (self.mine / path).write_text("x")
        self.assertEqual([m["path"] for m in self.r.view()["made"]], ["Projects/Hotaru/WIP/draft.svg"])

    def test_the_new_tools_are_his_alone(self):
        with mock.patch.object(takama_mcp, "ACCESS", {"role": "main"}):
            listed = {t["name"] for t in takama_mcp.handle({"id": 1, "method": "tools/list"})["result"]["tools"]}
        self.assertFalse(listed & {"taste", "about_me", "research"})


# -- before he wakes -------------------------------------------------------------------------------

@only_own_tests
class BeforeHeWakes(base.ResidentTests):
    def test_something_can_wait_for_him(self):
        view = self.r.owner({"resident": "hotaru", "home": True})
        self.assertEqual((view["agent"], view["awake"]), (None, False))
        desk = references.ReferenceDesk(self.s, self.root, host_dir=self.root / "nowhere")
        desk.file(view["world"], "a.txt", io.BytesIO(b"hi"), 2)
        self.assertEqual(len(self.r.view()["gifts"]), 1)
        self.host.tokens, self.host.url = None, ""
        with mock.patch("studio.launch.launch", side_effect=OSError("no")):
            resident.Resident._start(self.r, object(), view["world"], {"provider": "codex", "model": None})
        self.assertEqual(len(self.r.self.news()[0]), 1, "a start that failed told him nothing")
        with mock.patch("studio.launch.launch") as start:
            resident.Resident._start(self.r, object(), view["world"], {"provider": "codex", "model": None})
        self.assertIn("Projects/Hotaru/Gifts/a.txt", start.call_args.kwargs["task"])
        self.assertEqual(self.r.self.news()[0], [])
