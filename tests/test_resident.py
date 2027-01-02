"""Hotaru: what he may read and do, when he has time, and the wall between his reading and the web."""
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, mock
import json
import threading
import time

from tables import inspiration
from agents import read_scope
from agents import research
from resident import resident
from agents import resident_home as home
from tables import spatial
from studio import studio
import takama_mcp
from agents import provider_registry
from agents import grants
import test_spatial as base

NOW = 1_800_000_000.0


class ResidentTests(TestCase):
    def setUp(self):
        self.f = base.SpaceTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.s, self.root = self.f.s, self.f.root
        for path in ("Projects/Kibun/readings", "Areas/Career", "Me", "Projects/w/TAKAMA/threads", "Projects/w/TAKAMA/held"):
            (self.root / path).mkdir(parents=True, exist_ok=True)
        for path in ("Projects/Kibun/readings/a.md", "Areas/Career/cv.md", "Me/Me.md", "Projects/w/still.png",
                     "Projects/w/TAKAMA/threads/t.md", "Projects/w/w.md", "Projects/q/q.md"):
            (self.root / path).write_text("x")
        self.reading = {"five_hour": {"used": 10, "resets_at": NOW + 900}, "seven_day": {"used": 20, "resets_at": NOW + 9e4}}
        usage = SimpleNamespace(latest=lambda brand, *_: self.reading if brand == "claude" else None)
        self.off = set()
        self.host = SimpleNamespace(studio=self.s, viewer=self.f.viewer, usage=usage, _waking={}, lock=threading.RLock(),
                                    adapters={"claude": object(), "codex": object(), "hermes": object(), "gemini": object()},
                                    _ready=lambda name: name not in self.off, _validated_model=lambda p, m: m, _validated_effort=lambda p, m, e: e, state_root=self.root / "state", vault=self.root, wake_seat=mock.Mock(return_value=(True, None)))
        self.asked, self.askers = [], []
        self.r = resident.Resident(self.host, clock=lambda: NOW, ask=lambda q, brand, closed: self.asked.append(q) or self.askers.append(brand) or "Found. https://a.example")
        self.r._start = lambda adapter, world, seat: self.seat(world, **seat)
        self.sent = []
        self.s._outbox_for = lambda *a: None
        self.s.flush_outbox = self.sent.append
        self.s._reach_seat = lambda *a, **k: None

    def seat(self, world, provider="claude", model=None, effort=None):
        self.s.register(home.AGENT, name="Hotaru", role="pm", world=world, provider=provider, session="s1")
        self.s.update(home.AGENT, model=model, effort=effort)

    def wake(self):
        out = self.r.owner({"resident": "hotaru", "awake": True})
        for t in threading.enumerate():
            if t.name == "takama-resident":
                t.join()
        self.r.count()
        return out

    # -- starts and time awake ---------------------------------------------------------------------

    def test_a_failed_start_says_when_the_sign_in_expired(self):
        self.wake()
        self.assertIsNone(self.r.view()["problem"])
        self.s.update(home.AGENT, failed="Login expired · Please run /login")
        self.assertIn("sign-in has expired", self.r.view()["problem"])
        self.assertEqual(self.r.view()["signin"], "claude")
        before = len(self.r.record()["times"])
        self.r._starting = None
        self.r._start = lambda adapter, world, seat: self.s.update(home.AGENT, failed="Login expired · Please run /login")
        self.wake()
        self.r.tick(NOW + 90)
        self.assertEqual((len(self.r.record()["times"]), self.r.self.data()["n"]), (before, before), "a start that failed is no time awake")
        self.assertIn("sign-in has expired", self.r.needs()[0]["title"])
        self.r._starting = None
        self.r._start = lambda adapter, world, seat: self.s.update(home.AGENT, failed=None)
        self.wake()
        self.assertEqual((len(self.r.record()["times"]), self.r.self.data()["n"]), (before + 1, before + 1))
        self.assertEqual(self.r.needs(), [])
        self.assertIsNone(self.r.view()["signin"])
        self.s.update(home.AGENT, failed="Login expired · Please run /login")
        self.assertEqual(self.r.view()["why"], "could not start")
        self.s.update(home.AGENT, failed="OSError(2)")
        self.assertEqual(self.r.view()["problem"], "Hotaru could not start. Try waking him again.")
        self.assertIsNone(self.r.view()["signin"])

    def read(self):
        self.s.read(home.AGENT, self.s.direct_room(home.AGENT))

    def said(self):
        entry = self.s.store.tables["thread_entries"][self.sent[-1]]
        return self.s.book.texts(entry["thread"])[entry["id"]]

    def test_a_turn_that_is_one_call_counts_as_busy_however_long_it_takes(self):
        self.wake()
        self.s.turns[home.AGENT] = "2026-12-15T10:00:00+00:00"
        self.s.step(home.AGENT, "drawing")
        self.assertEqual(self.r.why_not(NOW + 9e4), "busy")
        self.assertFalse(self.r.tick(NOW + 9e4))
        self.assertEqual(self.r.view()["doing"], "drawing")

    def test_his_own_time_waits_until_he_has_read_what_robin_wrote(self):
        self.wake()
        self.read()
        now = time.time() + 2 * resident.BREATH
        self.s._outbox_for = lambda *a: lambda *b: {}
        self.s.robin_post(self.s.direct_room(home.AGENT), "What are you looking at?")
        self.assertEqual(self.r.why_not(now), "hearing Robin")
        self.assertFalse(self.r.tick(now))
        self.assertNotEqual(self.r.why_not(now + resident.UNREAD + 60), "hearing Robin")
        self.read()
        self.assertNotEqual(self.r.why_not(now), "hearing Robin")

    def moments(self):
        thread = self.s.direct_room(home.AGENT)
        return [t for t in self.s.book.texts(thread).values() if t.startswith(resident.OPENING)]

    def test_a_message_he_never_read_is_not_a_time_awake(self):
        self.wake()
        times, n, wait = len(self.r.record()["times"]), self.r.self.data()["n"], resident.UNREAD + 1
        self.assertTrue(self.r.tick(NOW + 61))
        for k in range(1, 30):
            self.r.tick(NOW + 61 + k * wait)
        self.assertEqual((len(self.r.record()["times"]), self.r.self.data()["n"]), (times, n))
        self.assertEqual(len(self.moments()), 1, "one message waits for him, not one for every half hour")
        self.assertEqual(self.sent, [self.sent[0]] * resident.RINGS)
        self.r.clock = lambda: NOW + 9e5
        self.assertEqual(self.r.view()["why"], "not answering")
        self.assertEqual([(x["kind"], x["agent"]) for x in self.r.needs()], [("away", home.AGENT)])
        self.read()
        self.r.tick(NOW + 9e5)
        self.assertEqual((len(self.r.record()["times"]), self.r.self.data()["n"]), (times + 1, n + 1), "read, so it counts, once")
        self.assertEqual(self.r.needs(), [])

    def test_robin_can_try_again_and_a_used_ring_is_rung_anew(self):
        self.wake()
        self.r.tick(NOW + 61)
        self.s._fact(self.sent[:1], home.AGENT, "delivered")
        for k in (1, 2):
            self.r.tick(NOW + 61 + k * (resident.UNREAD + 1))
        doorbells = [i for i in self.s.store.tables["outbox"].values() if i["body"] == "entry " + self.sent[0]]
        self.assertEqual(len(doorbells), 1, "the first doorbell was taken by a turn, so the reminder needs its own")
        self.assertEqual(self.r.why_not(NOW + 9e4), "not answering")
        self.wake()
        rings = len(self.sent)
        self.assertTrue(self.r.tick(NOW + 9e4))
        self.assertEqual((len(self.sent), len(self.moments())), (rings + 1, 1))
        self.assertEqual(self.r.why_not(NOW + 9e4 + 1), "waking")

    def test_a_first_turn_counts_once_he_does_something(self):
        self.r._start = lambda adapter, world, seat: (self.seat(world, **seat), self.s.update(home.AGENT, busy=True))
        self.wake()
        self.assertEqual(self.r.self.data()["n"], 0)
        self.r.refuse("practice", {})
        self.r.refuse("practice", {})
        self.assertEqual((self.r.self.data()["n"], len(self.r.record()["times"])), (1, 1))

    def test_a_first_turn_that_only_the_host_knows_of_is_not_counted_before_it_ends(self):
        self.r._start = lambda adapter, world, seat: (self.seat(world, **seat), self.s.turns.update({home.AGENT: NOW}))
        self.wake()
        self.assertEqual(self.r.self.data()["n"], 0)
        self.s.turns.clear()
        self.r.count()
        self.assertEqual((self.r.self.data()["n"], len(self.r.record()["times"])), (1, 1))

    def test_messages_he_never_read_do_not_count_as_times_awake(self):
        self.wake()
        n = self.r.self.data()["n"]
        thread = self.s.direct_room(home.AGENT)
        self.s.book.join(thread, "takama")
        ids = [self.s.book.post(thread, "takama", resident.OPENING + " %d" % k, to=[home.AGENT], kind="message")[0]["id"] for k in range(28)]
        other = self.s.book.post(thread, "takama", "Something else", to=[home.AGENT], kind="message")[0]["id"]
        self.r.self._change(lambda d: d.update(n=n + 28, quiet_at=n + 24))
        self.r.mind._change(lambda m: m.update(needs=dict.fromkeys(m["needs"], 0)))
        self.r._keep(sent={"id": ids[-1], "at": NOW, "gen": 0})
        self.r.tick(NOW + 9e4)
        self.assertEqual((self.r.self.data()["n"], self.r.self.data()["quiet_at"]), (n, n))
        self.assertEqual(set(self.r.mind.data()["needs"].values()), {80})
        unread = [i for i in ids + [other] if home.AGENT + ":" + i not in self.s.store.tables["consumed"]]
        self.assertEqual(unread, [ids[-1], other], "one message still waits for him, and nothing else was put aside")
        self.read()
        self.r.tick(NOW + 9e4)
        self.assertEqual(self.r.self.data()["n"], n + 1)

    # -- before he wakes ---------------------------------------------------------------------------

    def test_nothing_exists_until_robin_wakes_him(self):
        view = self.r.owner({"resident": True})
        self.assertEqual((view["awake"], view["why"], view["agent"]), (False, "resting", None))
        self.assertFalse(self.r.tick(NOW))
        self.assertFalse((self.root / home.FOLDER).exists())
        self.wake()
        self.assertTrue((self.root / "Projects/Hotaru/Hotaru.md").is_file())
        self.assertEqual(self.s.agent(home.AGENT)["world"], self.r.record()["world"])

    def test_his_words_to_begin_with_name_no_taste_and_no_subject(self):
        text = home.prompt(folder=home.FOLDER, sight="x", rules="r", handoff="h", room="evt", task=home.FIRST)
        for word in ("music", "song", "colour", "astronaut", "light", "composition", "philosoph"):
            self.assertNotIn(word, text.lower())
        self.assertIn("Nobody has decided what you like", text)

    # -- what he may read --------------------------------------------------------------------------

    def test_he_reads_taste_and_projects_but_never_private_or_held_things(self):
        self.wake()
        me = self.s.agent(home.AGENT)
        folder = self.s.store.tables["worlds"][me["world"]]["folder"]
        named = mock.patch.object(home, "tastes", return_value=["Projects/Kibun/readings"])
        named.start()
        self.addCleanup(named.stop)
        sight = read_scope.for_agent(self.root, "pm", folder, also=home.sights(self.s, me))
        real = Path(sight.vault)
        self.assertIn(real / "Projects/w", sight.folders)
        self.assertIn(real / "Projects/Kibun/readings", sight.folders)
        self.assertIn(real / "Projects/w/TAKAMA/threads", sight.private)
        self.assertIn(real / "Projects/w/TAKAMA/held", sight.private)
        self.assertFalse(any(read_scope._inside(real / p, f) for p in ("Me/Me.md", "Areas/Career/cv.md") for f in sight.folders))
        may = spatial._visible_file(self.s, self.f.viewer, me)
        self.assertTrue(may("Projects/w/still.png"))
        for path in ("Me/Me.md", "Areas/Career/cv.md", "Projects/w/TAKAMA/threads/t.md"):
            self.assertFalse(may(path), path)
        self.assertEqual({f["origin"] for f in inspiration.feed(self.s, self.f.viewer, me)["items"]} & {"Robin's taste", "w"}, {"Robin's taste", "w"})
        self.assertEqual(home.sights(self.s, self.s.agent("a")), ())
        self.assertFalse(spatial._visible_file(self.s, self.f.viewer, self.s.agent("a"))("Projects/q/q.md"))

    # -- his share of plans ------------------------------------------------------------------------

    def test_he_has_time_until_his_share_of_the_plan_is_used(self):
        self.wake()
        self.assertEqual(self.r.why_not(NOW), "taking a breath")
        self.assertTrue(self.r.tick(NOW + 61))
        self.assertTrue(self.said().startswith(resident.OPENING))
        self.s.update(home.AGENT, busy=True)
        self.assertFalse(self.r.tick(NOW + 200))
        self.s.update(home.AGENT, busy=False)
        self.reading["five_hour"]["used"] = 50
        self.assertEqual(self.r.why_not(NOW + 200), "out of energy")
        self.assertEqual(self.r.energy(NOW), {"left": 0, "known": True, "until": NOW + 900})
        self.reading["five_hour"]["used"] = 25
        self.assertEqual(self.r.energy(NOW)["left"], 50)
        self.assertEqual(self.r.why_not(NOW + 200), "waking", "the last moment is still unread")
        self.read()
        self.assertIsNone(self.r.why_not(NOW + 200))
        self.r.rest({"minutes": 10, "note": "look at the edges again"})
        self.assertEqual(self.r.why_not(NOW + 200), "resting by choice")
        self.reading["five_hour"]["used"] = 70
        self.assertFalse(self.r.tick(NOW + 700), "his own rest ending never spends more than his share")
        self.reading["five_hour"]["used"] = 5
        self.assertTrue(self.r.tick(NOW + 700))
        self.assertIn("look at the edges again", self.said())
        self.r.owner({"resident": "hotaru", "awake": False})
        self.assertEqual(self.r.why_not(NOW + 200), "resting")
        self.assertFalse(self.r.tick(NOW + 999))

    def test_a_rested_session_that_may_not_start_is_left_alone(self):
        self.wake()
        self.s.update(home.AGENT, stopped=True, session=None)
        self.host.charter = SimpleNamespace(may_wake=lambda *a, **k: (False, "8 agents are awake"))
        self.assertEqual(self.r.why_not(NOW + 61), "on hold")
        self.assertFalse(self.r.tick(NOW + 61))
        self.host.charter = SimpleNamespace(may_wake=lambda *a, **k: (True, None))
        self.assertTrue(self.r.tick(NOW + 61))

    def test_without_a_reading_he_still_stops(self):
        self.reading = None
        self.wake()
        count = 0
        for n in range(1, 40):
            count += self.r.tick(NOW + 61 * n)
            self.read()
        self.assertEqual(count, resident.UNKNOWN - 1)

    def test_a_long_turn_ends_when_his_share_is_used_but_never_what_robin_asked(self):
        self.wake()
        self.assertIsNone(self.r.spent())
        self.reading["five_hour"]["used"] = 100
        self.assertIn("used up", self.r.spent())
        self.s.book.post(self.s.direct_room(home.AGENT), studio.ROBIN, "What are you making?", to=[home.AGENT])
        self.assertIsNone(self.r.spent())
        self.reading.clear()
        self.assertIsNone(self.r.spent(), "without a reading there is nothing to go by")

    # -- what he may ask ---------------------------------------------------------------------------

    def test_he_cannot_start_direct_or_question_other_agents(self):
        self.wake()
        for name in ("propose_agent", "assign", "ask", "open_room", "propose_run", "stop", "report", "designos"):
            self.assertIsNotNone(self.r.refuse(name, {}), name)
        self.assertIsNotNone(self.r.refuse("post", {"thread": self.s.ensure_project_room("w")}))
        self.assertIsNone(self.r.refuse("post", {"thread": self.s.direct_room(home.AGENT)}))
        with mock.patch.object(takama_mcp, "ACCESS", {"role": "resident"}):
            listed = {t["name"] for t in takama_mcp.handle({"id": 1, "method": "tools/list"})["result"]["tools"]}
        self.assertEqual(listed, set(takama_mcp.RESIDENT_TOOLS))
        with mock.patch.object(takama_mcp, "ACCESS", {"role": "pm"}):
            listed = {t["name"] for t in takama_mcp.handle({"id": 1, "method": "tools/list"})["result"]["tools"]}
        self.assertFalse(listed & set(takama_mcp.RESIDENT_ONLY))

    def test_only_a_general_question_crosses_to_the_web(self):
        self.wake()
        for bad in ("What does Kibun say about light?", "Who is Robin and where do they work?", "Read Projects/w/w.md for me",
                    "What is in still.png exactly?", "Look at https://a.example now", "why", "Call 5551234567 for me please",
                    "What does  Ki\u200bbun say about light?", "Open evil.example for me please", "Call 617 555 0123 for me please"):
            (self.root / "Projects/Kibun/Kibun.md").write_text("x")
            with self.assertRaises(studio.ToolError, msg=bad):
                self.r.research({"question": bad})
        self.assertEqual(self.asked, [])
        for n in range(resident.ASKS):
            self.r.research({"question": "Why do cephalopods change colour, take %d?" % n})
        with self.assertRaises(studio.ToolError):
            self.r.research({"question": "And one more question about cephalopods?"})
        self.assertEqual(len(self.r.view()["asked"]), resident.ASKS)

    def test_a_guess_stays_here_and_comes_back_beside_what_was_found(self):
        self.wake()
        out = self.r.research({"question": "Why do shells grow in spirals?", "expect": "  Because of  Kibun and growth at one edge "})
        self.assertEqual(out["expected"], "Because of Kibun and growth at one edge", "his own words are not checked: they go nowhere")
        self.assertEqual(self.asked, ["Why do shells grow in spirals?"], "only the question crossed")
        self.assertEqual(self.r.view()["asked"][0]["expected"], out["expected"])
        self.assertNotIn("expected", self.r.research({"question": "Why is sea water salty at all?"}))
        for bad in ("", "   ", 7, "x" * (resident.EXPECT + 1)):
            with self.assertRaises(studio.ToolError):
                self.r.research({"question": "Why do shells grow in spirals?", "expect": bad})
        with self.assertRaises(studio.ToolError):
            self.r.research({"question": "Why do shells grow in spirals?", "also": 1})
        self.assertEqual(len(self.asked), 2, "a refused call asks nothing")

    # -- any brand ---------------------------------------------------------------------------------

    def test_he_can_think_with_any_brand_the_roster_lets_lead(self):
        self.assertEqual(self.r.brands(), list(provider_registry.leads()))
        self.off.add("claude")
        self.assertEqual(self.r.seat()["provider"], "codex", "no brand is required")
        self.off.clear()
        view = self.r.owner({"resident": "hotaru", "provider": "codex", "model": "gpt-x"})
        self.assertEqual((view["provider"], view["model"], view["label"]), ("codex", "gpt-x", "ChatGPT"))
        self.assertEqual(self.r.owner({"resident": "hotaru", "provider": "codex", "model": "gpt-x", "effort": "high"})["effort"], "high")
        with self.assertRaises(studio.ToolError):
            self.r.owner({"resident": "hotaru", "provider": "hermes", "model": None})
        self.wake()
        self.assertEqual((self.s.agent(home.AGENT)["provider"], self.s.agent(home.AGENT)["effort"]), ("codex", "high"))
        self.r.research({"question": "Why do shells grow in spirals?"})
        self.assertEqual(self.askers, ["codex"], "the same brand looks things up")

    def test_a_new_brand_in_the_roster_needs_no_change_here(self):
        roster = {**provider_registry.registry(), "newcomer": {"id": "newcomer", "label": "Newcomer (x)", "cost": "included",
                                                               "roles": ["main", "pm", "worker"], "default_model": None}}
        self.host.adapters["newcomer"] = object()
        with mock.patch.object(provider_registry, "registry", return_value=roster):
            self.r.owner({"resident": "hotaru", "provider": "newcomer", "model": None})
            self.wake()
            self.assertEqual(self.r.view()["label"], "Newcomer")
            self.r.research({"question": "Why do shells grow in spirals?"})
        self.assertEqual(self.askers, ["claude"], "a ready brand that can search asks for him")

    def test_each_brand_has_its_own_energy(self):
        self.wake()
        self.reading["five_hour"]["used"] = 90
        self.assertEqual(self.r.energy(NOW)["left"], 0)
        self.s.update(home.AGENT, provider="codex", gen=1)
        self.assertEqual(self.r.energy(NOW)["left"], 100)

    def test_six_times_only_counts_while_codex_says_nothing(self):
        self.wake()
        self.s.update(home.AGENT, provider="codex", gen=1)
        self.r._keep(times=[[NOW - 600 - i, "codex"] for i in range(6)], sent=None)
        self.assertEqual(self.r.why_not(NOW), "out of energy")
        says = {"at": NOW, "five_hour": {"used": 17, "resets_at": NOW + 900}, "seven_day": {"used": 39, "resets_at": NOW + 9e4}}
        self.host.usage.latest = lambda brand, *_: says if brand == "codex" else None
        self.assertEqual(self.r.energy(NOW), {"left": 51, "known": True, "until": None})
        self.assertIsNone(self.r.why_not(NOW))
        says["five_hour"]["used"] = 50
        self.assertEqual(self.r.energy(NOW), {"left": 0, "known": True, "until": NOW + 900})

    # -- every way out closed ----------------------------------------------------------------------

    def test_on_codex_every_way_out_is_closed(self):
        config = self.root / "config.toml"
        config.write_text('[mcp_servers.comfy-cloud]\nurl="x"\n[mcp_servers.stitch.env]\nKEY="secret"\n[other]\n')
        flags = " ".join(grants.codex_offline(config))
        for part in ('web_search="disabled"', "features.computer_use=false", "features.browser_use=false", "features.apps=false",
                     "mcp_servers.comfy-cloud.enabled=false", "mcp_servers.stitch.enabled=false"):
            self.assertIn(part, flags)
        self.assertNotIn("secret", flags)
        seen = {}

        def call(argv, **kw):
            seen.update(argv=argv, files=list(Path(kw["cwd"]).iterdir()))
            return SimpleNamespace(returncode=0, stdout='{"type":"item.completed","item":{"type":"agent_message","text":"ok"}}')
        with mock.patch("core.runtime_binaries.resolve", return_value="/bin/codex"):
            self.assertEqual(research.run("Why is the sky dark at night?", "codex", closed=[self.root], call=call), "ok")
        self.assertEqual(seen["files"], [])
        self.assertIn(str(self.root.resolve()), seen["argv"][2])
        self.assertIn("shell_tool", seen["argv"])
        self.assertEqual([a for a in seen["argv"] if a.startswith("web_search=")][-1], 'web_search="live"')

    def test_the_helper_has_the_web_and_nothing_else(self):
        seen = {}

        def call(argv, **kw):
            seen.update(argv=argv, files=list(Path(kw["cwd"]).iterdir()), cwd=kw["cwd"], env=kw["env"])
            return SimpleNamespace(returncode=0, stdout=json.dumps({"result": "ok"}))
        with mock.patch("core.runtime_binaries.resolve", return_value="/bin/claude"), mock.patch("agents.providers.claude_env", return_value={}):
            self.assertEqual(research.run("Why is the sky dark at night?", call=call), "ok")
        self.assertEqual(seen["files"], [])
        self.assertNotIn(str(self.root), " ".join(seen["argv"]) + seen["cwd"])
        self.assertEqual(seen["argv"][seen["argv"].index("--tools") + 1], "WebSearch,WebFetch")
        for flag in ("--restricted", "--strict-mcp-config", "--no-session-persistence"):
            self.assertIn(flag, seen["argv"])

    # -- what the owner sees -----------------------------------------------------------------------

    def test_what_robin_sees_is_what_is_in_his_folder(self):
        self.wake()
        mine = self.root / home.FOLDER
        (mine / "taste.md").write_text("I keep going back to edges.")
        (mine / "first.html").write_text("<p>")
        (mine / "TAKAMA").mkdir(exist_ok=True)
        (mine / "TAKAMA/handoff.md").write_text("x")
        (mine / "sneaky.md").symlink_to(self.root / "Me/Me.md")
        view = self.r.view()
        self.assertEqual(view["taste"], "I keep going back to edges.")
        self.assertEqual([m["path"] for m in view["made"]], ["Projects/Hotaru/first.html"])
