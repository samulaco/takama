"""Group: a card for each project, messages that go only where they are tagged, and PMs that rest when idle."""
import time
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from agents import providers
from host_case import HostCase, RecordingProvider
from core import studio_base
from server import cards
from studio import group
from tables import page_pictures

ROBIN = studio_base.ROBIN


class Fixture(HostCase):
    def project(self, name, *, session=True):
        """An open project with its PM. Returns (world, PM)."""
        world, pm = name.lower().replace(" ", "-"), "agt_pm_" + name.lower().replace(" ", "_")
        folder = self.vault / "Projects" / name
        folder.mkdir(parents=True)
        self.studio.add_world(world, folder, name=name)
        self.studio.register(pm, name=name + " PM", role="pm", world=world, provider="codex",
                             session="s-" + world if session else None, parent="agt_main")
        self.studio.update(pm, grant=["Projects/" + name])
        return world, pm

    def cards(self, world=None):
        return self.host.group_view(world)["cards"]

    def card(self, world):
        return next(c for c in self.cards(world) if c["world"] == world)

    def said(self, thread):
        return [e for e in self.studio.book.entries(thread) if e["from"] == ROBIN]


# -- the cards -------------------------------------------------------------------------------------

class Words(unittest.TestCase):
    def test_a_card_uses_the_reports_own_first_words_and_three_points(self):
        said, points = cards.words("## **The page is ready.**\nIt reads top to bottom now.\n\n- One [here](a.md)\n- `Two`\n- Three\n- Four\n\n"
                                   "What I need from you\n- An answer\n<details><summary>Details</summary>\n- More\n</details>")
        self.assertEqual(said, "The page is ready. It reads top to bottom now.")
        self.assertEqual(points, ["One here", "Two", "Three"])

    def test_tables_code_and_folded_details_are_left_out(self):
        said, points = cards.words("<details><summary>Log</summary>\nnoise\n</details>\n| a | b |\n|---|---|\n```\ncode\nDone.")
        self.assertNotIn("noise", said)
        self.assertNotIn("|", said)
        self.assertEqual(points, [])


class EightProjects(Fixture):
    def test_each_project_leads_with_one_thing_in_the_order_it_is_read(self):
        s = self.studio
        self.host.group_view()
        group.ensure(s)
        made = {n: self.project(n) for n in ("Asks", "Asks Twice", "Done", "Also Done", "Idea", "Reply", "Busy", "Quiet")}
        s.request_decision(made["Asks"][1], "Warm or cool?", ["Warm", "Cool"])
        s.request_decision(made["Asks Twice"][1], "Which cover?", ["One", "Two"])
        s.report(made["Asks Twice"][1], "I am stuck.", needs="The logo file")
        s.report(made["Done"][1], "The page is ready.\n- It loads fast")
        s.report(made["Also Done"][1], "The film is cut.")
        s.report(made["Idea"][1], "The map works.", idea="Try it at night")
        s.robin_post(s.project_room("reply"), "Can it be shorter?")
        s.post(made["Reply"][1], s.project_room("reply"), "Yes: forty seconds.")
        s.update(made["Busy"][1], busy=True)
        found = {c["world"]: c for c in self.cards()}
        self.assertEqual([c["section"] for c in self.cards()][:2], ["needs", "needs"])
        lead = {w: (c["section"], c["items"][0]["kind"] if c["items"] else None, len(c["items"])) for w, c in found.items()}
        self.assertEqual(lead["asks"], ("needs", "question", 1))
        self.assertEqual(lead["asks-twice"], ("needs", "question", 2))
        self.assertEqual(lead["done"], ("new", "result", 1))
        self.assertEqual(lead["idea"], ("new", "idea", 1))
        self.assertEqual(lead["reply"], ("new", "reply", 1))
        self.assertEqual(lead["busy"], ("work", None, 0))
        self.assertEqual(lead["quiet"], ("quiet", None, 0))
        self.assertEqual(found["reply"]["items"][0]["asked"], "Can it be shorter?")
        self.assertEqual(found["idea"]["items"][0]["idea"], "Try it at night")
        self.assertEqual(found["done"]["items"][0]["points"], ["It loads fast"])
        order = [c["section"] for c in self.cards()]
        self.assertEqual(order, sorted(order, key=["needs", "new", "work", "quiet"].index))

    def test_the_cards_hold_everything_waiting_for_the_owner(self):
        _, pm = self.project("Asks")
        self.studio.request_decision(pm, "Warm or cool?", ["Warm", "Cool"])
        self.studio.request_decision("agt_main", "Close Portfolio?", ["Yes", "No"])
        waiting = {n["entry"] for n in self.host.robin_state()["needs"]}
        self.assertEqual({i["entry"] for c in self.cards() for i in c["items"] if i["kind"] == "question"}, waiting)

    def test_a_question_answered_on_its_card_is_answered_in_the_project(self):
        world, pm = self.project("Asks")
        ask = self.studio.request_decision(pm, "Warm or cool?", ["Warm", "Cool"])
        self.studio.robin_decide(ask["id"], 0)
        answer = self.studio.book.replies_to(ask["id"])[0]
        self.assertEqual((answer["thread"], answer["to"]), (self.studio.project_room(world), [pm]))
        card = self.card(world)
        self.assertEqual(card["items"], [])
        self.assertEqual(card["before"][0]["answer"], "Warm")

    def test_a_question_without_a_picture_shows_the_last_one_handed_in_and_says_it_is_earlier(self):
        world, pm = self.project("Asks")
        (self.vault / "Projects/Asks/poster.png").write_bytes(b"x")
        report = self.studio.report(pm, "The poster is ready: `Projects/Asks/poster.png`")
        self.studio.robin_read_report(report["id"])
        self.studio.request_decision(pm, "Warm or cool?", ["Warm", "Cool"])
        (shown,) = self.card(world)["items"][0]["pictures"]
        handed = self.studio.store.tables["thread_entries"][report["id"]]["at"]
        self.assertEqual((shown["path"], shown["earlier"]), ("Projects/Asks/poster.png", handed))

    def test_an_idea_is_answered_like_a_report_and_leaves_its_card(self):
        world, pm = self.project("Idea")
        report = self.studio.report(pm, "The map works.", idea="Try it at night")
        self.studio.robin_answer_report(report["id"], "Yes, try it.")
        self.assertEqual(self.card(world)["items"], [])

    def test_old_words_are_not_news_and_read_ones_leave(self):
        world, pm = self.project("Reply")
        room = self.studio.project_room(world)
        self.studio.post(pm, room, "Something from last month.")
        group.ensure(self.studio)
        self.assertEqual(self.card(world)["items"], [])
        said = self.studio.post(pm, room, "Something new.")
        self.assertEqual(self.card(world)["items"][0]["text"], "Something new.")
        group.seen(self.studio, {"thread": room, "seq": said["seq"]})
        self.assertEqual(self.card(world)["items"], [])

    def test_words_he_has_not_seen_stay_when_he_answers_something_else(self):
        world, pm = self.project("Reply")
        room = self.studio.project_room(world)
        group.ensure(self.studio)
        (self.vault / "Projects/Reply/poster.txt").write_text("x")
        self.studio.post(pm, room, "The cut is ready to look at.")
        ask = self.studio.request_decision(pm, "Warm or cool?", ["Warm", "Cool"])
        report = self.studio.report(pm, "The page is ready.")
        new = lambda: [i["text"] for i in self.card(world)["items"] if i["kind"] == "reply"]
        for answer in (lambda: self.studio.robin_decide(ask["id"], 0),
                       lambda: self.studio.robin_changes(report["id"], "Make it wider."),
                       lambda: self.studio.robin_post(room, "Warmer here.", to=[pm], about={"path": "Projects/Reply/poster.txt"})):
            answer()
            self.assertEqual(new(), ["The cut is ready to look at."])
        self.host.robin_studio("group_post", {"text": "Thanks, I will look.", "projects": [world]})
        self.assertEqual(new(), [])


# -- leads that stopped or wait --------------------------------------------------------------------

class Leads(Fixture):
    def test_a_failed_lead_comes_before_its_own_questions_and_says_what_went_wrong(self):
        world, pm = self.project("Broken")
        self.studio.request_decision(pm, "Warm or cool?", ["Warm", "Cool"])
        self.studio.turn_ended(pm, ok=False, error="API Error: 500")
        card = self.card(world)
        self.assertEqual((card["section"], [i["need"] for i in card["items"]]), ("needs", ["failed", "decision"]))
        self.assertEqual(card["items"][0]["text"], "Broken PM stopped after an error: API Error: 500")
        self.assertTrue(card["items"][0]["at"])

    def test_a_failed_worker_or_a_lead_already_replaced_asks_nothing_of_the_owner(self):
        world, pm = self.project("Broken")
        self.studio.register("agt_w", name="w", role="worker", world=world, provider="codex", session="w", parent=pm)
        self.studio.update("agt_w", failed="boom")
        self.assertEqual(self.card(world)["items"], [])
        self.studio.update(pm, failed="boom")
        self.studio.register("agt_next", name="Next PM", role="pm", world=world, provider="codex", session="n", parent="agt_main")
        self.assertEqual(self.card(world)["items"], [])

    def test_the_owner_starts_a_failed_lead_again_with_its_access_its_workers_and_what_waits_for_it(self):
        world, pm = self.project("Broken")
        room = self.studio.project_room(world)
        self.studio.register("agt_w", name="w", role="worker", world=world, provider="codex", session="w", parent=pm)
        ask = self.studio.request_decision(pm, "Warm or cool?", ["Warm", "Cool"])
        self.studio.update(pm, failed="boom")
        self.studio.robin_decide(ask["id"], 0)
        self.assertIsNone(self.studio.pump(pm), "nothing reaches it while it is stopped")
        heard = []
        self.studio.deliverer.attach = SimpleNamespace(attached=lambda provider, session: False)
        self.codex.status = lambda session: SimpleNamespace(busy=False)
        self.codex.deliver = lambda session, notice, **more: heard.append((session, notice)) or session
        self.assertEqual(self.host.robin_studio("start_again", {"agent": pm}), {"restarted": pm})
        self.settle(lambda: self.studio.agent(pm)["session"] == "sess-pm" and not self.host._waking)
        agent = self.studio.agent(pm)
        self.assertEqual((agent.get("failed"), agent.get("failed_at"), agent.get("stopped"), agent["grant"]), (None, None, None, ["Projects/Broken"]))
        self.assertNotIn("as first given", self.codex.specs[-1].prompt)
        self.assertEqual((self.studio.project_pm(world)["id"], self.studio.agent("agt_w")["parent"]), (pm, pm))
        self.studio.pump(pm)
        self.assertEqual([session for session, _ in heard], ["sess-pm"])
        self.assertIn(room, heard[0][1])
        self.assertEqual(self.card(world)["items"], [])

    def test_a_lead_that_cannot_start_again_keeps_its_failure(self):
        world, pm = self.project("Broken")
        self.studio.update(pm, failed="boom")
        self.host.charter.live_agents = 1
        for _ in range(2):
            with self.assertRaisesRegex(studio_base.Conflict, "Broken PM could not restart: 1 agents are already running. Try again"):
                self.host.robin_studio("start_again", {"agent": pm})
            self.assertEqual(self.studio.agent(pm)["failed"], "boom")
            self.assertEqual((self.card(world)["section"], self.card(world)["items"][0]["need"]), ("needs", "failed"))
        self.host.charter.live_agents = 8
        self.assertEqual(self.host.robin_studio("start_again", {"agent": pm}), {"restarted": pm})
        self.settle(lambda: self.studio.agent(pm)["session"] == "sess-pm" and not self.host._waking)
        self.assertIsNone(self.studio.agent(pm).get("failed"))

    def test_only_a_failed_lead_starts_again(self):
        _, pm = self.project("Fine")
        with self.assertRaisesRegex(studio_base.Conflict, "not stopped by an error"):
            self.host.robin_studio("start_again", {"agent": pm})
        self.studio.update("agt_main", failed="boom")
        with self.assertRaisesRegex(studio_base.ToolError, "does not lead a project"):
            self.host.robin_studio("start_again", {"agent": "agt_main"})

    def test_main_stopped_by_an_error_has_a_card_and_takes_no_message(self):
        self.studio.update("agt_main", failed="boom")
        self.assertEqual(self.card("desk")["items"][0]["need"], "failed")
        with self.assertRaisesRegex(studio_base.Conflict, "Main needs your help first"):
            self.host.robin_studio("group_post", {"text": "Hello", "main": True})

    def test_a_usage_limit_says_when_the_lead_goes_on(self):
        world, pm = self.project("Limited")
        self.studio.update(pm, paused=studio_base.USAGE_LIMIT + "18:00")
        self.assertEqual(self.card(world)["items"][0]["text"], "Limited PM reached its usage limit and goes on by itself at 18:00")


# -- writing in Group ------------------------------------------------------------------------------

class Writing(Fixture):
    def send(self, **body):
        return self.host.robin_studio("group_post", body)["sent"]

    def rung(self):
        return set(self.studio.store.tables.get("receipts", {}))

    def test_a_line_without_a_tag_is_a_note_and_wakes_nobody(self):
        self.project("One")
        before = self.rung()
        sent = self.send(text="Think about the ending")
        self.assertTrue(sent[0]["note"])
        self.assertEqual(self.rung(), before)
        self.assertEqual(self.host.group_view()["notes"][0]["text"], "Think about the ending")

    def test_the_chat_shows_what_he_wrote_and_who_it_went_to(self):
        one, two = self.project("One"), self.project("Two")
        self.send(text="Think about the ending")
        self.send(text="Shorter, please", projects=[one[0], two[0]], main=True)
        said = self.host.group_view()["said"]
        self.assertEqual([(line["text"], line["to"]) for line in said],
                         [("Think about the ending", []), ("Shorter, please", [one[0], two[0], "desk"])])

    def test_a_tag_reaches_exactly_one_agent_in_its_own_conversation(self):
        one, two = self.project("One"), self.project("Two")
        before = self.rung()
        sent = self.send(text="Shorter, please", projects=[one[0]])
        self.assertEqual(len(sent), 1)
        self.assertEqual(self.rung() - before, {sent[0]["entry"] + ":" + one[1]})
        self.assertEqual(len(self.said(self.studio.project_room(one[0]))), 1)
        self.assertEqual(self.said(self.studio.project_room(two[0])), [])

    def test_several_tags_give_each_its_own_copy(self):
        one, two = self.project("One"), self.project("Two")
        self.send(text="Use the new logo", projects=[one[0], two[0]])
        for world, _ in (one, two):
            text = self.studio.book.texts(self.studio.project_room(world)).values()
            self.assertEqual(list(text), ["Use the new logo"])

    def test_nothing_is_sent_when_one_of_them_has_no_lead(self):
        one = self.project("One")
        with self.assertRaisesRegex(studio_base.Conflict, "Portfolio has no lead yet"):
            self.send(text="Hello", projects=[one[0], "portfolio"])
        self.assertEqual(self.said(self.studio.project_room(one[0])), [])

    def test_main_answers_in_group_knowing_the_card(self):
        self.project("One")
        self.send(text="Is this late?", main=True, about="one")
        own = group.thread(self.studio)
        entry = self.said(own)[-1]
        self.assertEqual(entry["to"], ["agt_main"])
        self.assertIn("the card of One", self.studio.book.texts(own)[entry["id"]])
        self.assertIn("It is Main Group", self.studio.thread_hint(own, "agt_main"))
        self.assertEqual(next(c for c in self.cards() if c["world"] == "desk")["waits"]["text"], "Is this late?")
        self.studio.post("agt_main", own, "No, it is on time.")
        card = next(c for c in self.cards() if c["world"] == "desk")
        self.assertEqual((card["section"], card["items"][0]["asked"]), ("new", "Is this late?"))
        self.assertEqual(self.said(self.studio.desk_thread()), [], "Main's private conversation stays out of it")
        self.assertEqual([i["text"] for i in self.host.group_view()["heard"]], ["No, it is on time."])

    def test_an_answered_question_stays_in_the_chat_as_settled(self):
        world, pm = self.project("One")
        asked = self.studio.request_decision(pm, "Warm or cool?", ["Warm", "Cool"])
        self.assertEqual(self.card(world)["earlier"], [])
        self.studio.robin_decide(asked["id"], 0)
        card = self.card(world)
        self.assertNotIn("Warm or cool?", [i["text"] for i in card["items"]])
        self.assertEqual([(i["text"], i["answer"]) for i in card["earlier"]], [("Warm or cool?", "Warm")])

    def test_a_report_he_answered_stays_with_his_answer_and_when(self):
        world, pm = self.project("One")
        report = self.studio.report(pm, "The page is ready.")
        self.studio.robin_answer_report(report["id"], "Good, ship it")
        item = self.card(world)["earlier"][0]
        self.assertEqual((item["text"], item["answer"], bool(item["answered"])), ("The page is ready.", "Good, ship it", True))

    def test_a_reply_goes_to_the_one_who_wrote_the_message_and_says_which(self):
        one, two = self.project("One"), self.project("Two")
        room = self.studio.project_room(one[0])
        line = self.studio.post(one[1], room, "The cut is 42 seconds.", to=[ROBIN])
        before = self.rung()
        sent = self.send(text="Make it 30", projects=[one[0], two[0]], reply=line["id"])
        self.assertEqual(self.rung() - before, {sent[0]["entry"] + ":" + one[1], sent[1]["entry"] + ":" + two[1]})
        texts = self.studio.book.texts(room)
        self.assertIn("replying to this message of yours: “The cut is 42 seconds.”", texts[sent[0]["entry"]])
        self.assertEqual(self.studio.book.texts(self.studio.project_room(two[0]))[sent[1]["entry"]], "Make it 30")
        said = self.host.group_view()["said"][-1]
        self.assertEqual((said["text"], said["re"], said["quote"]), ("Make it 30", line["id"], {"world": one[0], "text": "The cut is 42 seconds."}))
        with self.assertRaisesRegex(studio_base.ToolError, "not here any more"):
            self.send(text="Again", projects=[one[0]], reply="nothing")

    def test_a_line_reaches_the_lead_alone_even_when_it_says_everyone(self):
        world, pm = self.project("One")
        self.studio.register("agt_w", name="Worker", role="worker", world=world, provider="codex", session="s-w", parent=pm)
        self.studio.book.join(self.studio.project_room(world), "agt_w")
        before = self.rung()
        sent = self.send(text="@everyone shorter, please", projects=[world])
        self.assertEqual(self.rung() - before, {sent[0]["entry"] + ":" + pm})

    def test_a_line_he_saw_or_replied_to_here_stays_in_the_chat(self):
        world, pm = self.project("One")
        room = self.studio.project_room(world)
        self.cards()
        first = self.studio.post(pm, room, "Scene two is drawn.", to=[ROBIN])
        self.assertEqual(self.card(world)["items"][0]["entry"], first["id"])
        group.seen(self.studio, {"thread": room, "seq": first["seq"], "entry": first["id"]})
        card = self.card(world)
        self.assertEqual((card["items"], [i["entry"] for i in card["earlier"]]), ([], [first["id"]]))
        second = self.studio.post(pm, room, "Scene three too.", to=[ROBIN])
        self.send(text="Good", projects=[world], reply=second["id"])
        self.assertEqual([i["entry"] for i in self.card(world)["earlier"]], [first["id"], second["id"]])
        self.assertEqual(self.card(world)["earlier"][0]["full"], "Scene two is drawn.")


# -- PMs that rest ---------------------------------------------------------------------------------

class Rests(Fixture):
    def quiet(self, name, *, minutes=90, handoff=True):
        world, pm = self.project(name)
        folder = self.vault / "Projects" / name / "TAKAMA"
        folder.mkdir(exist_ok=True)
        if handoff:
            (folder / "handoff.md").write_text("Where it stands", encoding="utf-8")
        since = datetime.now(timezone.utc) - timedelta(minutes=minutes)
        self.studio.update(pm, handoff="Projects/" + name + "/TAKAMA/handoff.md", idle_since=since.isoformat())
        return world, pm

    def test_a_pm_left_alone_for_an_hour_rests_and_stops_counting(self):
        _, pm = self.quiet("Old")
        _, recent = self.quiet("Recent", minutes=10)
        before = self.host.charter.usage(self.studio)["alive"]
        self.host.rest_idle()
        self.assertEqual((self.studio.agent(pm)["stopped"], self.studio.agent(pm)["rest"]), (True, "idle"))
        self.assertFalse(self.studio.agent(recent).get("stopped"))
        self.assertEqual(self.host.charter.usage(self.studio)["alive"], before - 1)

    def test_it_stays_up_while_a_worker_of_its_own_is_at_work_or_a_wake_up_is_set(self):
        _, pm = self.quiet("Old")
        self.studio.register("agt_w", name="w", role="worker", world="old", provider="codex", session="w", parent=pm)
        self.studio.update("agt_w", busy=True)
        self.host.rest_idle()
        self.assertFalse(self.studio.agent(pm).get("stopped"))
        self.studio.update("agt_w", busy=False)
        self.studio.wake_me(pm, 30, "Look at the render")
        self.host.rest_idle()
        self.assertFalse(self.studio.agent(pm).get("stopped"))

    def test_it_stays_up_while_a_worker_is_in_a_turn_that_only_the_host_knows_of(self):
        _, pm = self.quiet("Old")
        self.studio.register("agt_w", name="w", role="worker", world="old", provider="codex", session="w", parent=pm)
        working = self.host.charter.usage(self.studio)["working"]
        self.studio.turns["agt_w"] = studio_base._now_iso()
        self.assertEqual(self.host.charter.usage(self.studio)["working"], working + 1, "the limits count it as working too")
        self.host.rest_idle()
        self.host.make_room()
        self.assertFalse(self.studio.agent(pm).get("stopped"))
        del self.studio.turns["agt_w"]
        self.studio.update("agt_w", stopped=True, session=None)
        self.host._waking["agt_w"] = "old"
        self.host.rest_idle()
        self.assertFalse(self.studio.agent(pm).get("stopped"), "a worker being woken is about to work")
        del self.host._waking["agt_w"]
        self.studio.turns[pm] = studio_base._now_iso()
        self.host.rest_idle()
        self.assertFalse(self.studio.agent(pm).get("stopped"), "nor in its own turn")
        del self.studio.turns[pm]
        self.host.rest_idle()
        self.assertTrue(self.studio.agent(pm)["stopped"])

    def test_the_owners_line_to_a_resting_lead_waits_for_a_place_and_is_read_when_one_is_free(self):
        world, pm = self.project("Asleep")
        self.studio.update(pm, stopped=True, rest="idle", session=None)
        busy = [self.project("B" + str(n))[1] for n in range(8)]
        for agent in busy:
            self.studio.update(agent, busy=True)
        heard = []
        self.studio.deliverer.attach = SimpleNamespace(attached=lambda provider, session: False)
        self.codex.status = lambda session: SimpleNamespace(busy=False)
        self.codex.deliver = lambda session, notice, **more: heard.append(session) or session
        for text in ("Make it slower", "And quieter"):
            self.host.robin_studio("group_post", {"text": text, "projects": [world]})
        agent = self.studio.agent(pm)
        self.assertEqual((agent["stopped"], agent["wake_owed"]["why"]), (True, "8 agents are already running"))
        seat = next(a for a in self.host.robin_state()["agents"] if a["id"] == pm)
        self.assertEqual((seat["state"], seat["queued"]), ("resting", "8 agents are already running"))
        card = self.card(world)
        self.assertEqual((card["section"], card["queued"]), ("work", [pm]))
        said = [line for line in self.activity() if "stays resting" in line]
        self.assertEqual(said, ["Asleep PM stays resting: 8 agents are already running. It starts when a place is free"])
        self.host.wake_waiting()
        self.assertTrue(self.studio.agent(pm)["stopped"])
        self.assertEqual(len([line for line in self.activity() if "stays resting" in line]), 1, "said once")
        for agent in busy[:2]:
            self.studio.update(agent, busy=False, stopped=True, rest="robin")
        self.host.wake_waiting()
        self.settle(lambda: self.studio.agent(pm)["session"] == "sess-pm" and not self.host._waking)
        agent = self.studio.agent(pm)
        self.assertEqual((agent.get("stopped"), agent.get("wake_owed")), (None, None))
        self.assertEqual(self.card(world)["queued"], [])
        self.studio.pump(pm)
        self.assertEqual(heard, ["sess-pm"])

    def limited(self, provider):
        """The brand's plan is used up from now on: its starts and turns fail with its own words."""
        def refuse(*a, **k):
            raise providers.ProviderError("codex exec failed: You've hit your usage limit. Try again in 30 minutes.")
        provider.start = provider.deliver = refuse

    def test_a_lead_that_wakes_on_a_used_up_plan_rests_until_the_limit_lifts_and_then_wakes_by_itself(self):
        world, pm = self.project("Asleep")
        self.studio.update(pm, stopped=True, rest="idle", session=None, model="gpt-6", grant=["Projects/Asleep"], restart_task="Cut it")
        start, deliver = self.codex.start, self.codex.deliver
        self.limited(self.codex)
        self.host.robin_studio("group_post", {"text": "Make it slower", "projects": [world]})
        self.settle(lambda: self.studio.agent(pm).get("cooldown") and not self.host._waking)
        agent = self.studio.agent(pm)
        self.assertEqual((agent["stopped"], agent.get("failed"), agent["model"], agent["grant"], agent["restart_task"]),
                         (True, None, "gpt-6", ["Projects/Asleep"], "Cut it"))
        self.assertTrue(any("usage limit; it waits until" in line for line in self.activity()))
        self.assertFalse(any("failed to start" in line for line in self.activity()))
        seat = next(a for a in self.host.robin_state()["agents"] if a["id"] == pm)
        self.assertEqual((seat["state"], bool(seat["limit"]), seat["wakes"]), ("resting", True, True))
        self.host.wake_waiting()
        self.assertFalse(self.host._waking, "it does not try again before the limit lifts")
        self.assertEqual(self.host.wake_seat(pm)[0], False)
        self.codex.start, self.codex.deliver = start, deliver
        self.host.wake_waiting()
        self.assertTrue(self.studio.agent(pm)["stopped"])
        self.assertEqual(self.host.keeper.lift_cooldowns(now=time.time() + 31 * 60), [pm])
        self.host.wake_waiting()
        self.settle(lambda: self.studio.agent(pm)["session"] and not self.host._waking)
        agent = self.studio.agent(pm)
        self.assertEqual((agent.get("stopped"), agent.get("cooldown"), agent.get("wake_owed")), (None, None, None))
        self.assertIsNone(next(a for a in self.host.robin_state()["agents"] if a["id"] == pm)["limit"])

    def test_another_brand_takes_over_at_once_from_one_whose_plan_is_used_up(self):
        world, pm = self.project("Asleep")
        self.studio.update(pm, stopped=True, rest="idle", session=None)
        self.limited(self.codex)
        self.host.adapters["claude"] = RecordingProvider("sess-claude")
        self.host.robin_studio("group_post", {"text": "Make it slower", "projects": [world]})
        self.settle(lambda: self.studio.agent(pm).get("cooldown") and not self.host._waking)
        self.host.robin_seat({"agent": pm, "provider": "claude"})
        self.host.wake_waiting()
        self.settle(lambda: self.studio.agent(pm)["session"] and not self.host._waking)
        self.assertEqual((self.studio.agent(pm)["provider"], self.studio.agent(pm).get("cooldown")), ("claude", None))

    def test_a_message_that_meets_a_used_up_plan_is_read_after_the_limit(self):
        world, pm = self.project("Awake")
        self.studio.deliverer.attach = SimpleNamespace(attached=lambda provider, session: False)
        self.codex.status = lambda session: SimpleNamespace(busy=False)
        self.limited(self.codex)
        self.host.robin_studio("group_post", {"text": "Make it slower", "projects": [world]})
        self.studio.pump(pm)
        agent = self.studio.agent(pm)
        self.assertEqual((bool(agent["cooldown"]), agent["held_uncertain"], agent.get("failed")), (True, False, None))
        self.assertTrue(next(a for a in self.host.robin_state()["agents"] if a["id"] == pm)["limit"])
        self.assertIsNone(self.studio.pump(pm), "nothing is sent while it waits")
        heard = []
        self.codex.deliver = lambda session, notice, **more: heard.append(session) or session
        self.host.keeper.lift_cooldowns(now=time.time() + 31 * 60)
        self.studio.pump(pm)
        self.assertEqual(heard, [agent["session"]])

    def test_a_wake_that_waits_is_dropped_when_the_owner_stops_the_agent_or_its_lead_fails(self):
        world, pm = self.project("Asleep")
        self.studio.update(pm, stopped=True, rest="idle", session=None)
        self.host.charter.live_agents = 1
        self.host.robin_studio("group_post", {"text": "Make it slower", "projects": [world]})
        self.assertTrue(self.studio.agent(pm)["wake_owed"])
        self.studio.update(pm, failed="boom")
        self.host.wake_waiting()
        self.assertIsNone(self.studio.agent(pm)["wake_owed"])
        self.assertIsNone(next(a for a in self.host.robin_state()["agents"] if a["id"] == pm)["queued"])
        self.studio.update(pm, failed=None)
        self.assertEqual(self.host.wake_seat(pm, by_robin=True), (False, "1 agents are already running"))
        self.assertIsNone(self.studio.agent(pm)["wake_owed"], "only a message that waits is owed a wake")

    def test_one_whose_handoff_lags_is_asked_for_it_first(self):
        world, pm = self.quiet("Old", handoff=False)
        self.studio.post(pm, self.studio.project_room(world), "The colour is settled.")
        now = time.time()
        self.host.rest_idle(now)
        self.assertFalse(self.studio.agent(pm).get("stopped"))
        self.assertEqual(self.studio.agent(pm)["idle_ask"], now)
        path = self.vault / "Projects" / "Old" / "TAKAMA" / "handoff.md"
        path.write_text("The colour is settled", encoding="utf-8")
        self.host.rest_idle(now + 60)
        self.assertTrue(self.studio.agent(pm)["stopped"])

    def test_with_eight_projects_open_a_worker_can_still_start(self):
        pms = [self.quiet("P" + str(n), minutes=20 + n)[1] for n in range(8)]
        self.assertIsNotNone(self.host.charter.over_limit(self.studio, "p0"))
        launch_calls = []
        self.host._run_launch = lambda record, **kw: launch_calls.append(record["request"]["name"])
        self.studio.update(pms[0], grant=["Projects/P0"])
        self.host.call_tool(pms[0], "propose_agent", {"role": "worker", "name": "maker", "provider": "codex", "task": "Draw."})
        self.settle(lambda: launch_calls)
        self.assertEqual(launch_calls, ["maker"])
        rested = [p for p in pms if self.studio.agent(p).get("stopped")]
        self.assertIn(pms[7], rested, "the one left alone longest gave its place")
        self.assertNotIn(pms[0], rested, "the one that asked keeps its own")
        for record in self.store.tables["launches"].values():
            self.store.commit({"launches": {record["id"]: {**record, "status": "started"}}})


# -- pictures of pages -----------------------------------------------------------------------------

class PagePictures(Fixture):
    def test_a_page_in_a_report_gets_its_picture_once(self):
        world, pm = self.project("Site")
        (self.vault / "Projects" / "Site" / "index.html").write_text("<h1>Hello</h1>", encoding="utf-8")
        shots = []

        def shoot(url, size, wait, full, out):
            shots.append(url)
            out.write_bytes(b"png")
        self.host.page_pictures = page_pictures.PagePictures(self.studio, self.host.viewer, shoot=shoot, run=lambda fn: fn())
        for text in ("The page is ready.", "Still the same page."):
            self.studio.report(pm, text, files=["Projects/Site/index.html"])
        self.assertEqual(len(shots), 1)
        shown = self.card(world)["items"][0]["pictures"]
        self.assertTrue(shown[0]["path"].startswith("Projects/Site/TAKAMA/Pictures/index-"))
        self.assertTrue((self.vault / shown[0]["path"]).is_file())

    def test_a_page_that_cannot_be_opened_leaves_the_file_name(self):
        world, pm = self.project("Site")
        (self.vault / "Projects" / "Site" / "index.html").write_text("<h1>Hello</h1>", encoding="utf-8")

        def shoot(*args):
            raise page_pictures.capture.CaptureError("no browser here")
        self.host.page_pictures = page_pictures.PagePictures(self.studio, self.host.viewer, shoot=shoot, run=lambda fn: fn())
        self.studio.report(pm, "The page is ready.", files=["Projects/Site/index.html"])
        item = self.card(world)["items"][0]
        self.assertEqual((item["pictures"], item["open"]), ([], ["Projects/Site/index.html"]))


if __name__ == "__main__":
    unittest.main()
