"""Hotaru's needs, the thoughts he holds or lets wait, and what sleep does with them."""
from types import SimpleNamespace
from unittest import mock

from tables import practice
from agents import resident_home as home
from resident import resident_mind as mind
from studio import studio
import takama_mcp
from host_case import only_own_tests
import test_resident_self as self_base

HOUR = 3600
NOTHING = SimpleNamespace(random=lambda: 1.0, choice=lambda xs: xs[0], sample=lambda xs, n: xs[:n])
TOGETHER = SimpleNamespace(random=lambda: 0.0, choice=lambda xs: xs[0], sample=lambda xs, n: xs[:n])


@only_own_tests
class MindTests(self_base.SelfTests):
    def setUp(self):
        super().setUp()
        self.m = self.r.mind
        self.m.rng = NOTHING

    def stretch(self, after=61, left=90):
        """One more time awake, the way ``tick`` does it. Returns what he is told."""
        self.now += after
        self.m.doze(self.now, False)
        self.m.begin(left)
        said = self.r.moment(self.s.agent(home.AGENT), self.now)
        self.me.begin()
        return said

    def needs(self):
        return self.m.data()["needs"]

    def think(self, action, **args):
        return self.m.tool({"action": action, **args})

    def see(self, name):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
        self.me.saw([name])

    # -- needs -------------------------------------------------------------------------------------

    def test_needs_sink_with_time_awake_and_never_with_time_that_passes(self):
        before = self.needs()
        self.now += 90 * self_base.DAY
        self.assertEqual(self.needs(), before)
        self.stretch()
        self.assertEqual(self.needs(), {k: v - mind.DRIFT for k, v in before.items()})

    def test_something_new_fills_him_and_the_same_place_fills_him_less(self):
        rises = []
        for name in ("one", "two", "three"):
            self.stretch()
            at = self.needs()["discovery"]
            self.see("Projects/w/" + name + ".png")
            rises.append(self.needs()["discovery"] - at)
        self.assertEqual(rises, sorted(rises, reverse=True))
        self.assertGreater(rises[0], 2 * rises[2])
        at = self.needs()["discovery"]
        self.stretch()
        self.see("Projects/w/one.png")
        self.assertEqual(self.needs()["discovery"], at - mind.DRIFT, "seen before: nothing new")

    def test_the_same_form_again_does_not_keep_him_full_and_another_form_does(self):
        self.make("a.html", "<input type=range>")
        for _ in range(6):
            self.stretch()
            self.m.made(["Projects/Hotaru/a.html"])
            self.m.made(["Projects/Hotaru/a.html"])
        low = self.needs()["range"]
        self.assertLessEqual(low, mind.LOW, "six times the same form in a row leaves it low")
        self.make("b.html", "<script>new AudioContext()</script>")
        self.m.made(["Projects/Hotaru/b.html"])
        self.assertGreaterEqual(self.needs()["range"], min(100, low + mind.GAIN))
        self.assertIn("sound", self.m.data()["last"]["range"]["what"])

    def test_forms_come_from_what_is_in_the_file(self):
        for name, text, form in (("a.html", "<p>", "a still page"), ("b.html", "requestAnimationFrame(f)", "moving pictures"),
                                 ("c.html", "<button>requestAnimationFrame(f)", "a tool or something to touch"),
                                 ("d.html", "getContext('webgl')", "3D"), ("e.md", "x", "writing"), ("f.svg", "<svg>", "a drawing")):
            self.make(name, text)
            self.assertEqual(self.m.form("Projects/Hotaru/" + name), form)

    def test_only_a_guess_can_turn_out_wrong(self):
        with self.assertRaises(studio.ToolError):
            self.think("surprised", what="they were blue")
        at = self.needs()["surprise"]
        self.r.research({"question": "Why do shells grow in spirals?", "expect": "growth at one edge"})
        guessed = self.needs()["surprise"]
        self.assertGreater(guessed, at)
        self.think("surprised", what="most of them turn the same way")
        self.assertGreater(self.needs()["surprise"], guessed)
        with self.assertRaises(studio.ToolError):
            self.think("surprised", what="once for each guess")

    def test_social_is_words_between_him_and_someone(self):
        self.stretch()
        self.assertEqual(self.needs()["social"], mind.START - 2 * mind.DRIFT)
        self.s._outbox_for = lambda *a: lambda *b: {}
        self.s.robin_post(self.s.direct_room(home.AGENT), "I like the second one.")
        self.stretch()
        self.assertEqual(self.m.data()["last"]["social"]["what"], "Robin wrote to you")
        after = self.needs()["social"]
        self.stretch()
        self.assertEqual(self.needs()["social"], after - mind.DRIFT, "one message counts once")
        piece = {"id": "piece_1", "by": "a", "name": "A", "world": "w", "title": "Tides", "text": "x", "from": [], "at": "2027-01-01T00:00:00+00:00",
                 "versions": [], "replies": [{"id": "r", "by": home.AGENT, "stance": "adds", "text": "y", "at": "2099-01-01T00:00:00+00:00"}]}
        self.s.store.commit({"commons_pieces": {"piece_1": piece}})
        self.stretch()
        self.assertEqual(self.m.data()["last"]["social"]["what"], "Tides")

    # -- thoughts ----------------------------------------------------------------------------------

    def test_he_holds_a_few_and_the_rest_wait(self):
        for what in ("tides in a glass", "a clock without hands", "salt that sings"):
            self.think("take", what=what, because="it was there")
        with self.assertRaises(studio.ToolError) as full:
            self.think("take", what="a fourth", because="more")
        self.assertIn("room for 3", str(full.exception))
        out = self.think("keep", what="a fourth")
        self.assertEqual((len(out["on_your_mind"]), [t["what"] for t in out["waiting"]]), (3, ["a fourth"]))
        self.think("put_down", id=out["on_your_mind"][0]["id"])
        out = self.think("take", id=out["waiting"][0]["id"], because="it is the odd one")
        self.assertEqual(self.r.view()["mind"]["going"]["because"], "it is the odd one")
        self.stretch()
        self.assertEqual(self.r.view()["mind"]["going"]["what"], "a fourth", "the reason stays while he holds the thought")
        self.think("put_down", id=self.r.view()["mind"]["going"]["id"])
        self.assertIsNone(self.r.view()["mind"]["going"])
        self.think("take", id=self.think("read")["waiting"][0]["id"], because="x")
        out = self.think("read")
        out = self.think("done", id=out["on_your_mind"][0]["id"])
        self.assertEqual(len(out["on_your_mind"]), 2)
        self.assertEqual(len(self.r.view()["mind"]["done"]), 1, "kept for Robin")
        for bad in ({"action": "take", "what": "x"}, {"action": "take", "because": "x"}, {"action": "done"}, {"action": "keep", "what": " "},
                    {"action": "put_down", "id": "tho_none"}, {"action": "keep", "what": "x", "id": "y"}, {"action": "nap"}, {}):
            with self.assertRaises(studio.ToolError, msg=bad):
                self.m.tool(bad)

    def test_tired_he_holds_fewer_and_what_does_not_fit_waits(self):
        for what in ("tides in a glass", "a clock without hands", "salt that sings"):
            self.think("take", what=what, because="x")
        said = self.stretch(left=20)
        self.assertIn("You are tired: 20% of your energy is left.", said)
        view = self.r.view()["mind"]
        self.assertEqual((view["room"], len(view["held"]), len(view["waiting"])), (2, 2, 1))
        self.assertIsNone(self.stretch(left=90) and self.m.data()["mood"], "it passes when his energy is back")

    # -- sleep -------------------------------------------------------------------------------------

    def test_a_nap_clears_his_mind_and_a_long_sleep_sorts_it(self):
        self.think("take", what="broken marks along a curve", because="x")
        self.assertIsNone(self.m.doze(self.now + 600, False), "ten minutes is not a nap")
        self.assertEqual(self.m.doze(self.now + mind.NAP, False)["kind"], "nap")
        self.assertIsNone(self.m.doze(self.now + mind.NAP + 60, False), "once for each rest")
        self.assertEqual([t["what"] for t in self.r.view()["mind"]["waiting"]], ["broken marks along a curve"])
        self.think("keep", what="broken marks along the curve")
        night = self.m.doze(self.now + mind.SLEEP, False)
        self.assertEqual((night["kind"], night["joined"], night["cleared"]), ("sleep", 1, 1))
        waiting = self.r.view()["mind"]["waiting"]
        self.assertEqual((len(waiting), waiting[0]["also"]), (1, ["broken marks along a curve"]))
        self.assertEqual(len(self.r.view()["mind"]["nights"]), 1, "one rest is one line")

    def test_he_does_not_sleep_while_he_works(self):
        self.m.doze(self.now + 5 * HOUR, True)
        self.assertIsNone(self.m.doze(self.now + 5 * HOUR + 60, False))

    def test_an_old_thought_fades_but_is_never_lost(self):
        self.think("keep", what="salt that sings")
        for _ in range(mind.FADES):
            self.again(days=1)
        self.m.doze(self.now + mind.SLEEP, False)
        out = self.think("read")
        self.assertEqual((out["waiting"], len(out["faded"])), ([], 1))
        self.assertEqual(len(self.think("take", id=out["faded"][0]["id"], because="it came back")["on_your_mind"]), 1)

    # -- going back --------------------------------------------------------------------------------

    def bored(self):
        return self.r.view()["mind"]["bored"]

    def test_going_back_within_a_day_bores_him_and_sleep_takes_it_away(self):
        said = ""
        for i in range(5):
            said = self.stretch()
            self.see("Projects/w/still.png")
        self.assertEqual((self.bored()["level"], self.bored()["of"][0]["times"]), (4 * mind.BORES, 5))
        self.see("Projects/w/still.png")
        self.assertEqual(self.bored()["level"], 4 * mind.BORES, "once in each time awake")
        said = self.stretch()
        self.assertIn("You are bored: you went back to still in 5 times awake today.", said)
        self.assertIn("Boredom is at 60 of 100. It falls when you sleep.", said)
        self.assertEqual(self.m.around(), 7, "he is shown more of what is around")
        self.stretch(after=mind.NAP)
        self.assertEqual(self.bored()["level"], 2 * mind.BORES)
        self.stretch(after=mind.SLEEP)
        self.assertEqual(self.bored()["level"], 0)
        self.assertEqual(self.r.view()["mind"]["nights"][0]["bored"], [2 * mind.BORES, 0])

    def test_one_time_awake_adds_only_so_much_boredom(self):
        names = ["Projects/w/%d.png" % i for i in range(6)]
        for _ in range(2):
            self.stretch()
            for name in names:
                self.see(name)
        self.assertEqual(self.bored()["level"], mind.MOST)

    def test_a_form_a_question_and_a_thought_can_bore_him_too(self):
        for i in range(2):
            self.stretch()
            (self.mine / ("p%d.html" % i)).write_text("<title>x</title>")
            self.m.made([home.FOLDER + "/p%d.html" % i])
            out = practice.tool(self.s, self.f.viewer, home.AGENT, {"action": "begin", "title": "Gaps", "question": "How much of a line can go?", "next": "try"})
            self.r.practised({"action": "begin"}, out)
        self.assertEqual({(x["kind"], x["what"]) for x in self.bored()["of"]}, {("form", "a still page"), ("question", "How much of a line can go?")})
        self.assertIn("- How much of a line can go?", self.stretch(), "the question itself stays where it was")

    def test_a_new_day_starts_the_count_again_and_grows_an_interest(self):
        for i in range(3):
            self.again(days=1)
            self.see("Projects/w/still.png")
            self.see("Projects/w/still.png")
        self.assertEqual(self.bored()["level"], 0)
        interest = self.r.view()["mind"]["interests"][0]
        self.assertEqual((interest["what"], interest["days"], interest["level"], interest["faded"]), ("still", 3, 60, False))
        self.assertIn("What you came back to on separate days:\n- still: 3 days, last on ", self.stretch(after=mind.SLEEP))
        for _ in range(mind.FADES):
            self.again(days=1)
        self.assertTrue(self.r.view()["mind"]["interests"][0]["faded"])

    def test_one_long_afternoon_is_no_interest_and_the_same_subject_on_two_days_is(self):
        for question in ("Why does sand ripple under water?", "Why does sand ripple under the water?"):
            self.stretch()
            self.r.research({"question": question})
        self.assertEqual(self.r.view()["mind"]["interests"], [])
        self.assertEqual(self.bored()["of"][0]["times"], 2)
        self.r.clock = lambda: self.now
        self.again(days=1)
        self.r.research({"question": "Why does sand ripple under water?"})
        self.assertEqual([(x["kind"], x["days"]) for x in self.r.view()["mind"]["interests"]], [("asked", 2)])

    def test_an_older_record_keeps_its_values_under_the_new_name(self):
        old = {**self.m.data(), "needs": {"discovery": 10, "surprise": 20, "range": 30, "company": 40}, "last": {"company": {"n": 1, "what": "x"}},
               "recent": {"company": ["Robin"]}, "aside": ["q"], "log": [{"kind": "sleep", "at": 1, "n": 1, "cleared": 0, "joined": 0, "faded": 0, "aside": ["q"], "pair": None}]}
        del old["bored"], old["same"]
        self.s.store.commit({"resident": {mind.ROW: old}})
        data = self.m.data()
        self.assertEqual((data["needs"]["social"], data["last"]["social"]["what"], data["recent"]["social"], data["bored"]), (40, "x", ["Robin"], 0))
        self.stretch()
        self.assertEqual(set(self.s.store.tables["resident"][mind.ROW]["needs"]), set(mind.NEEDS))
        self.assertTrue(self.r.view()["mind"]["nights"])

    def test_his_memory_file_is_copied_before_he_sorts_it(self):
        note = self.mine / "TAKAMA/handoff.md"
        note.parent.mkdir(exist_ok=True)
        note.write_text("## Goal\n\nthe gap\n")
        said = self.stretch(after=mind.SLEEP)
        self.assertIn("Your memory file is 3 lines long", said)
        self.assertEqual(note.read_text(), "## Goal\n\nthe gap\n", "TAKAMA never edits it")
        self.assertEqual([f.read_text() for f in self.r.keeper.kept()["memory.md"]], ["## Goal\n\nthe gap\n"])
        self.stretch(after=mind.SLEEP)
        self.assertEqual(len(self.r.keeper.kept()["memory.md"]), 1, "the same text is kept once")

    # -- waking ------------------------------------------------------------------------------------

    def test_how_he_wakes_has_a_cause(self):
        self.see("Projects/w/still.png")
        self.think("keep", what="salt that sings")
        self.assertIn("You woke up rested: you slept long.", self.stretch(after=mind.SLEEP))
        self.m.rng = TOGETHER
        said = self.stretch(after=mind.SLEEP)
        self.assertIn("You woke up inspired: two things came together", said)
        self.assertIn("by chance:\n- Projects/w/still.png\n- salt that sings", said)
        self.assertEqual(self.r.view()["mind"]["room"], 4)
        self.m.rng = NOTHING
        for _ in range(4):
            self.assertNotIn("You woke up", self.stretch(), "said once")
        self.assertEqual(self.r.view()["mind"]["mood"], None)
        self.assertIn("You woke up restless: ", self.stretch(after=mind.SLEEP))
        self.assertIn("You woke up tired: 10%", self.stretch(after=mind.NAP, left=10))

    def test_someone_who_was_here_before_is_not_told_things_nobody_counted(self):
        self.s.store.commit({"resident": {mind.ROW: None}})
        self.me._change(lambda d: d.update(n=40))
        said = self.stretch()
        self.assertNotIn("tired", said)
        for _ in range(4):
            said = self.stretch()
        self.assertIn("TAKAMA hasn't seen yet that you opened something new to you", said)

    def test_what_is_outside_comes_first_and_is_new_to_him(self):
        for name in ("p.png", "q.png"):
            (self.root / "Projects/w" / name).write_text("x")
        self.think("keep", what="salt that sings")
        self.me.saw(["Projects/w/p.png"])
        said = self.stretch()
        self.assertNotIn("Projects/w/p.png", said)
        self.assertIn("Projects/w/q.png", said)
        self.assertLess(said.index("around"), said.index("salt that sings"))
        said = self.stretch(after=mind.SLEEP)
        self.assertLess(said.index("You woke up"), said.index("around"))

    def test_what_keeps_coming_back_is_a_count_and_waits_behind_what_does_not(self):
        for name, title in (("a", "Marks arriving"), ("b", "Marks, one by one"), ("c", "Between the marks"), ("d", "A shell")):
            self.make(name + ".html", "<title>" + title + "</title><input>")
        self.think("keep", what="more marks on a curve")
        self.think("keep", what="salt that sings")
        said = self.stretch(after=mind.SLEEP)
        self.assertIn('"marks" is in 4 of the last 6 titles, questions and thoughts', said)
        self.assertIn("4 of the last 4 things you made are a tool or something to touch", said)
        self.assertLess(said.index("salt that sings"), said.index("more marks on a curve"))
        for word in ("should", "must", "try ", "better", "improve", "stop "):
            self.assertNotIn(word, said)

    def test_a_like_grows_when_it_takes_forms_and_goes_out(self):
        self.make("a.html", "<input>")
        self.say("Projects/Hotaru/a.html")
        self.assertEqual(self.me.likes()[0]["stage"], "interest")
        self.make("b.svg", "<svg>")
        self.make("c.md", "x")
        self.me.taste({"action": "sign", "id": self.me.likes()[0]["id"], "signs": ["Projects/Hotaru/b.svg", "Projects/Hotaru/c.md"]})
        self.assertEqual(self.me.likes()[0]["stage"], "hobby")
        node = {"id": "n1", "kind": "file", "path": "Projects/Hotaru/b.svg"}
        self.s.store.commit({"space_heads": {"w": 1}, "space_frames": {"w:1": {"revision": 1, "changed": {"n1": node}, "order": ["n1"]}}})
        self.assertEqual(self.me.likes()[0]["stage"], "out")

    def test_his_real_day_goes_through_the_host(self):
        """The same parts as they run in Aki: ``tick`` after hours of being closed."""
        self.think("take", what="salt that sings", because="x")
        self.r.clock = lambda: self.now
        self.reading["five_hour"]["resets_at"] = self.reading["seven_day"]["resets_at"] = self.now + 9e5
        self.now += 5 * HOUR
        self.assertTrue(self.r.tick(self.now))
        said = self.said()
        self.assertIn("You woke up", said)
        self.assertIn("1 put down", said)
        self.assertIn("mind", self.r.view())

    def test_the_tool_is_his_alone(self):
        self.assertIsNone(self.r.refuse("thoughts", {}))
        with mock.patch.object(takama_mcp, "ACCESS", {"role": "pm"}):
            listed = {t["name"] for t in takama_mcp.handle({"id": 1, "method": "tools/list"})["result"]["tools"]}
        self.assertNotIn("thoughts", listed)
