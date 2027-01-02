"""Rooms: who wakes, pause, crew rooms, notes."""
import tempfile
import unittest
from pathlib import Path

from agents import delivery
from server import owner_api
from studio import studio as studio_mod
from core import threads
from core.coordination_store import CoordinationStore
from core.turns import TurnReceipts
from host_case import fake_mailroom
from work import references as refs_mod

MAIN, PM, DESIGNER, WRITER, OTHER = "agt_main", "agt_pm01", "agt_designer", "agt_writer", "agt_other"
ROBIN = studio_mod.ROBIN


class NoProvider:
    synchronous = False

    def status(self, session):
        raise AssertionError("no delivery in these tests")


class Rooms(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = Path(self.tmp.name)
        self.store = CoordinationStore(self.vault / "state")
        self.mail = fake_mailroom()
        self.deliverer = delivery.Deliverer({"fake": NoProvider()}, None, TurnReceipts(self.store))
        self.s = studio_mod.Studio(self.store, threads.ThreadBook(self.store), self.mail, self.deliverer,
                                   vault=self.vault)
        self.s.add_world("ferry", self.vault / "Projects" / "Night Ferry", name="Night Ferry")
        self.s.add_world("other", self.vault / "Projects" / "Other", name="Other")
        desk = self.s.book.open("desk", self.vault / "Operations", "Desk", [MAIN, ROBIN])
        self.s.set_desk(desk["id"])
        self.s.register(MAIN, name="Main", role="main", world="desk", provider="fake", session="m")
        self.s.register(PM, name="PM", role="pm", world="ferry", provider="fake", session="p", parent=MAIN)
        self.s.register(DESIGNER, name="designer", role="worker", world="ferry", provider="fake", session="d",
                        parent=PM)
        self.s.register(WRITER, name="writer", role="worker", world="ferry", provider="fake", session="w", parent=PM)
        self.s.register(OTHER, name="other", role="worker", world="other", provider="fake", session="o")
        self.room = self.s.project_room("ferry")

    def tearDown(self):
        self.tmp.cleanup()

    def to_of(self, entry):
        return sorted(entry["to"])

    # -- the project room --------------------------------------------------------------------------

    def test_a_pm_gets_the_project_room_and_its_crew_joins(self):
        record = self.s.book.thread(self.room)
        self.assertEqual(record["room"], "project")
        self.assertEqual(record["lead"], PM)
        self.assertEqual(record["participants"], sorted([PM, DESIGNER, WRITER, ROBIN]))
        self.assertIsNone(self.s.project_room("other"), "a world without a PM has no room yet")
        self.assertTrue(Path(record["path"]).is_file(), "the room is a Markdown file in the project")

    # -- who wakes ---------------------------------------------------------------------------------

    def test_a_plain_message_goes_to_the_lead_only(self):
        entry = self.s.robin_post(self.room, "Where are we with the board?")
        self.assertEqual(self.to_of(entry), [PM])
        held = [k for k in self.store.tables.get("receipts", {}) if k.startswith(entry["id"] + ":")]
        self.assertEqual(held, [entry["id"] + ":" + PM], "only the lead gets a doorbell")

    def test_mentions_wake_only_who_is_named(self):
        self.assertEqual(self.to_of(self.s.robin_post(self.room, "@designer what if the title is smaller?")), [DESIGNER])
        self.assertEqual(self.to_of(self.s.robin_post(self.room, "@Designer and @writer, one line each")),
                         [DESIGNER, WRITER])
        self.assertEqual(self.to_of(self.s.robin_post(self.room, "@everyone quick check-in")), [DESIGNER, PM, WRITER])
        self.assertEqual(self.to_of(self.s.robin_post(self.room, "email me@designer.com")), [PM],
                         "an @ inside a word is not a mention")

    def test_a_reply_goes_to_its_author(self):
        question = self.s.post(DESIGNER, self.room, "Robin, warm or cool grade?", to=[ROBIN])
        answer = self.s.robin_post(self.room, "Warm.", reply_to=question["id"])
        self.assertEqual(self.to_of(answer), [DESIGNER])

    def test_robin_naming_someone_from_the_project_brings_them_in(self):
        room = self.s.open_room("ferry", "lookdev", [PM, DESIGNER])
        self.assertNotIn(WRITER, self.s.book.thread(room["id"])["participants"])
        entry = self.s.robin_post(room["id"], "@writer second opinion on take 2?")
        self.assertEqual(self.to_of(entry), [WRITER])
        self.assertIn(WRITER, self.s.book.thread(room["id"])["participants"])
        self.assertEqual(self.to_of(self.s.robin_post(room["id"], "@other hello")), [PM],
                         "agents from other projects are not pulled in")

    def test_agents_follow_the_same_rule(self):
        self.assertEqual(self.to_of(self.s.post(DESIGNER, self.room, "Take 3 is up.")), [PM])
        self.assertEqual(self.to_of(self.s.post(PM, self.room, "Board is ready for you.")), [ROBIN],
                         "the lead's plain message is for Robin, who reads every room")
        self.assertEqual(self.to_of(self.s.post(PM, self.room, "@writer draft the titles")), [WRITER])
        self.assertEqual(self.to_of(self.s.post(DESIGNER, self.room, "noted", to=[WRITER])), [WRITER])

    def test_workers_still_reach_main_only_through_their_pm(self):
        room = self.s.open_room("ferry", "review", [PM, DESIGNER, MAIN])
        with self.assertRaises(studio_mod.ToolError):
            self.s.post(DESIGNER, room["id"], "@Main can you look?")
        self.assertEqual(self.to_of(self.s.post(PM, room["id"], "@Main can you look?")), [MAIN])

    # -- pause and hold ----------------------------------------------------------------------------

    def test_a_paused_room_keeps_its_doorbells_until_resumed(self):
        published = []
        self.mail.publish = lambda item: published.append(item["id"])
        self.s.robin_room(self.room, {"paused": True})
        entry = self.s.robin_post(self.room, "@designer when you can")
        self.assertEqual(published, [])
        self.assertEqual(len(self.store.tables.get("room_held", {})), 1)
        self.s.robin_room(self.room, {"paused": False})
        self.assertEqual(len(published), 1)
        self.assertEqual(self.store.tables.get("room_held", {}), {})
        self.assertEqual(self.to_of(entry), [DESIGNER])

    def test_someone_removed_while_paused_is_not_woken_on_resume(self):
        published = []
        self.mail.publish = lambda item: published.append(item["to"])
        self.s.robin_room(self.room, {"paused": True})
        self.s.robin_post(self.room, "@designer @writer when you can")
        self.s.robin_room(self.room, {"members": [PM, DESIGNER]})
        self.s.robin_room(self.room, {"paused": False})
        self.assertEqual(published, [DESIGNER], "only who is still in the room")
        self.assertEqual(self.store.tables.get("room_held", {}), {})

    def test_doorbells_rung_before_a_pause_or_a_removal_wait_or_drop_at_delivery(self):
        class Delivery:
            def __init__(self, envelope):
                self.envelope = envelope
        acked = []
        self.mail.ack = lambda items: acked.extend(items)
        entry = self.s.robin_post(self.room, "@designer @writer one more thing")
        bells = {to: Delivery({"id": "evt_" + to, "to": to, "thread": self.room, "body": "entry " + entry["id"], "at": "2026-10-21T00:00:00+00:00"})
                 for to in (DESIGNER, WRITER)}
        self.s.robin_room(self.room, {"paused": True})
        self.assertEqual(self.s._room_now(DESIGNER, [bells[DESIGNER]]), [], "paused since: held, not delivered")
        parked = list(self.store.tables.get("room_held", {}).values())
        self.assertEqual([(p["to"], p["body"]) for p in parked], [(DESIGNER, "entry " + entry["id"])])
        self.assertNotEqual(parked[0]["id"], "evt_" + DESIGNER, "a new transport id: the bus would drop a repeat")
        self.s.robin_room(self.room, {"members": [PM, DESIGNER]})
        self.assertEqual(self.s._room_now(WRITER, [bells[WRITER]]), [], "removed since: dropped")
        self.assertEqual({d.envelope["id"] for d in acked}, {"evt_" + DESIGNER, "evt_" + WRITER})
        published = []
        self.mail.publish = lambda item: published.append((item["id"], item["to"]))
        self.s.robin_room(self.room, {"paused": False})
        self.assertEqual(published, [(parked[0]["id"], DESIGNER)], "the resume carries it again")

    def test_announced_references_go_to_the_lead_whatever_their_links_say(self):
        desk = refs_mod.ReferenceDesk(self.s, self.vault, host_dir=self.vault / "host", trash=self.vault / "Trash")
        for url in ("https://example.com/@everyone", "https://example.com/@Main"):
            record = desk.link("ferry", url)
            entry = owner_api.announce_references(self.s, desk, "ferry", [record["id"]])
            self.assertEqual(self.to_of(entry), [PM], url)
        self.assertNotIn(MAIN, self.s.book.thread(self.room)["participants"], "nobody was pulled into the room")

    def test_robin_can_hold_one_agent(self):
        self.s.robin_hold(DESIGNER)
        self.assertIsNone(self.s.pump(DESIGNER), "a held agent is never woken")
        view = owner_api.state(self.s)
        seat = next(a for a in view["agents"] if a["id"] == DESIGNER)
        self.assertEqual((seat["state"], seat["hold"]), ("held", "robin"))
        self.assertEqual([n for n in view["needs"] if n["agent"] == DESIGNER], [], "his own pause asks nothing of him")
        self.s.release(DESIGNER)
        self.assertFalse(self.s.agent(DESIGNER).get("paused"))

    def test_a_hold_only_robin_can_settle_still_reaches_him(self):
        self.s.update(DESIGNER, paused="chain")
        self.s.robin_hold(PM)
        self.assertEqual({n["agent"] for n in owner_api.state(self.s)["needs"]}, {DESIGNER, PM})

    def test_what_main_asks_about_a_project_waits_with_that_project(self):
        for extra, world in (({"close_world": "ferry"}, "ferry"), ({"run_request": {"world": "other", "hours": 2}}, "other"),
                             ({"signal": {"world": "gone"}}, "desk"), (None, "desk")):
            card = self.s.post(MAIN, self.s.desk_thread(), "What about it?", to=["robin"], kind="decision",
                               extra={"options": ["Yes", "No"], **(extra or {})})
            need = next(n for n in owner_api.state(self.s)["needs"] if n["entry"] == card["id"])
            self.assertEqual(need["world"], world, extra)

    # -- settings ----------------------------------------------------------------------------------

    def test_room_settings_change_lead_and_members(self):
        room = self.s.open_room("ferry", "lookdev", [PM, DESIGNER])
        self.s.robin_room(room["id"], {"members": [PM, DESIGNER, WRITER], "lead": DESIGNER})
        record = self.s.book.thread(room["id"])
        self.assertEqual(record["lead"], DESIGNER)
        self.assertIn(WRITER, record["participants"])
        self.s.robin_room(room["id"], {"members": [DESIGNER], "lead": DESIGNER})
        self.assertEqual(self.s.book.thread(room["id"])["participants"], sorted([DESIGNER, ROBIN]))
        with self.assertRaises(studio_mod.ToolError):
            self.s.robin_room(room["id"], {"lead": WRITER})
        with self.assertRaises(studio_mod.ToolError):
            self.s.robin_room(room["id"], {"members": [OTHER]})

    def test_rooms_are_listed_for_the_sidebar(self):
        self.s.open_room("ferry", "lookdev", [PM, DESIGNER])
        rooms = owner_api.state(self.s)["rooms"]
        self.assertEqual([r["kind"] for r in rooms], ["project", "work"])
        self.assertTrue(rooms[0]["project"])
        self.assertEqual(rooms[1]["members"], [DESIGNER, PM])

    # -- crew and direct rooms ---------------------------------------------------------------------

    def test_a_pm_opens_a_room_for_its_own_crew_only(self):
        result = self.s.open_room_tool(PM, "titles", [WRITER])
        record = self.s.book.thread(result["thread"])
        self.assertEqual((record["lead"], record["room"]), (PM, "work"))
        self.assertIn(ROBIN, record["participants"], "Robin is in every room")
        with self.assertRaises(studio_mod.ToolError):
            self.s.open_room_tool(PM, "x", [OTHER])
        with self.assertRaises(studio_mod.ToolError):
            self.s.open_room_tool(DESIGNER, "x", [WRITER])

    def test_direct_rooms_are_made_once_and_main_is_the_desk(self):
        first = self.s.direct_room(DESIGNER)
        self.assertEqual(self.s.direct_room(DESIGNER), first)
        self.assertEqual(self.s.direct_room(MAIN), self.s.desk_thread())
        self.assertEqual(self.to_of(self.s.robin_post(first, "hi")), [DESIGNER])
        self.assertEqual(self.to_of(self.s.post(DESIGNER, first, "hello")), [ROBIN])

    # -- what the page shows -----------------------------------------------------------------------

    def test_agent_conversations_show_as_side_lines_in_the_room(self):
        self.s.assign(PM, DESIGNER, "Three lookdev frames, warm grade.")
        view = owner_api.thread_view(self.s, self.room)
        self.assertEqual(view["thread"]["room"]["lead"], PM)
        self.assertEqual(view["thread"]["room"]["budget"]["per_agent"], self.deliverer.receipts.limits.agent_turns)
        side = view["side"]
        self.assertEqual(len(side), 1)
        self.assertEqual((side[0]["from_name"], side[0]["to_names"], side[0]["kind"]), ("PM", ["designer"], "assignment"))
        self.assertEqual(side[0]["title"], "Three lookdev frames, warm grade.")

    def test_attachments_are_checked_and_written_into_the_record(self):
        frame = self.vault / "Projects" / "Night Ferry" / "WIP" / "frame-2.png"
        frame.parent.mkdir(parents=True)
        frame.write_bytes(b"png")
        entry = self.s.robin_post(self.room, "@designer this one", attachments=[
            {"path": "Projects/Night Ferry/WIP/frame-2.png", "region": [0.1, 0.2, 0.3, 0.25]}])
        self.assertEqual(entry["attachments"][0]["region"], [0.1, 0.2, 0.3, 0.25])
        self.assertIn("Attached: `Projects/Night Ferry/WIP/frame-2.png` region at 10%, 20% (30% × 25%)", entry["text"])
        text = Path(self.s.book.thread(self.room)["path"]).read_text()
        self.assertIn("frame-2.png", text, "the room's file says what the message points at")
        for bad in ([{"path": "../etc/passwd"}], [{"path": "Projects/Night Ferry/nope.png"}],
                    [{"path": "Projects/Night Ferry/WIP/frame-2.png", "region": [0, 0, 2, 1]}]):
            with self.assertRaises(studio_mod.ToolError):
                self.s.robin_post(self.room, "x", attachments=bad)

    def test_a_pinned_note_goes_to_the_maker(self):
        take = self.vault / "Projects" / "Night Ferry" / "WIP" / "take-2.mp4"
        take.parent.mkdir(parents=True)
        take.write_bytes(b"mp4")
        self.s.update(DESIGNER, grant=["Projects/Night Ferry/WIP"])
        self.s.report(DESIGNER, "Take 2 is ready.", files=["Projects/Night Ferry/WIP/take-2.mp4"])
        entry = owner_api.pin_note(self.s, self.vault, "Projects/Night Ferry/WIP/take-2.mp4", "Hold this shot longer",
                                 {"time": 14.5})
        self.assertEqual((entry["thread"], self.to_of(entry)), (self.room, [DESIGNER]))
        self.assertEqual(entry["about"], {"path": "Projects/Night Ferry/WIP/take-2.mp4", "time": 14.5})
        self.assertIn("About `Projects/Night Ferry/WIP/take-2.mp4` at 00:14.50", entry["text"])

    def test_the_doorbell_says_how_to_address_people_in_a_room(self):
        hint = self.s.thread_hint(self.room)
        self.assertIn("@name", hint)
        self.assertIn("goes to PM", hint)
        self.assertEqual(self.s.thread_hint(self.s.desk_thread()), "")
        self.assertIs(self.deliverer.hint.__func__, studio_mod.Studio.thread_hint)

    def test_a_project_asks_robin_in_its_own_conversation_and_main_in_mains(self):
        for seat in (PM, DESIGNER):
            entry = self.s.request_decision(seat, "Warm or cool?", ["Warm", "Cool"])
            self.assertEqual(entry["thread"], self.s.project_room("ferry"))
            self.assertEqual(entry["to"], [ROBIN])
            answer = self.s.robin_decide(entry["id"], 0)
            self.assertEqual((answer["thread"], answer["to"]), (entry["thread"], [seat]))
        desk = self.s.desk_thread()
        self.assertFalse([e for e in self.s.book.entries(desk) if e["kind"] == "decision"])
        self.assertEqual(self.s.request_decision(MAIN, "Close it?", ["Yes", "No"])["thread"], desk)

    def test_needs_and_open_items_say_what_they_are(self):
        self.s.request_decision(PM, "Warm or cool grade for the ferry?\nMore detail here.", ["Warm", "Cool"])
        need = next(n for n in owner_api.state(self.s)["needs"] if n["kind"] == "decision")
        self.assertEqual(need["title"], "Warm or cool grade for the ferry?")
        self.s.update(DESIGNER, grant=["Projects/Night Ferry"])
        self.s.report(DESIGNER, "Take 2 is ready.")
        listed = owner_api.threads_list(self.s, "ferry")["threads"]
        items = [i for t in listed for i in t["open"]]
        self.assertIn("Take 2 is ready.", [i["title"] for i in items])

    def test_nobody_is_woken_by_an_empty_address_list(self):
        _, recipients = self.s.book.post(self.room, ROBIN, "a line for the record", to=[])
        self.assertEqual(recipients, [])

    def test_the_budget_names_its_lowest_member(self):
        now = self.deliverer.receipts.clock()
        self.store.commit({"agent_turns": {DESIGNER: [now, now, now], PM: [now]}})
        budget = owner_api.room_budget(self.s, self.s.book.thread(self.room))
        limit = self.deliverer.receipts.limits.agent_turns
        self.assertEqual(budget["lowest"], {"agent": DESIGNER, "name": "designer", "turns_left": limit - 3})
        self.assertEqual(budget["turns_left"], limit - 3, "the room's own count is its lowest member's")
        empty = self.s.open_room("ferry", "nobody yet", [])
        self.assertIsNone(owner_api.room_budget(self.s, self.s.book.thread(empty["id"]))["lowest"])

    def test_a_room_saved_with_an_old_mode_and_round_still_opens_and_hides_nothing(self):
        room = self.s.open_room("ferry", "titles", [PM, DESIGNER, WRITER])
        self.s.book.update(room["id"], mode="takes", loop={"critic": WRITER, "rounds": 2, "used": 1},
                           round={"asked": [DESIGNER, WRITER], "answered": [], "entry": "evt_old"})
        take = self.s.post(DESIGNER, room["id"], "NIGHT FERRY in condensed caps", to=[ROBIN])
        self.assertIn(take["id"], [e["id"] for e in self.s.read(WRITER, room["id"])])
        self.assertEqual(owner_api.thread_view(self.s, room["id"])["thread"]["title"], "titles")

    # -- who gets a note ---------------------------------------------------------------------------

    def _reported_take(self, name="take-2.mp4"):
        take = self.vault / "Projects" / "Night Ferry" / "WIP" / name
        take.parent.mkdir(parents=True, exist_ok=True)
        take.write_bytes(b"take")
        self.s.update(DESIGNER, grant=["Projects/Night Ferry/WIP"])
        self.s.report(DESIGNER, "It is ready.", files=["Projects/Night Ferry/WIP/" + name])
        return "Projects/Night Ferry/WIP/" + name

    def test_a_note_to_the_recorded_maker_goes_to_the_room(self):
        path = self._reported_take()
        entry = owner_api.pin_note(self.s, self.vault, path, "Hold it longer", {}, to=DESIGNER)
        self.assertEqual((entry["thread"], self.to_of(entry)), (self.room, [DESIGNER]))

    def test_a_pm_who_shows_robin_a_workers_file_does_not_become_its_maker(self):
        path = self._reported_take()
        self.s.update(PM, grant=["Projects/Night Ferry"])
        self.s.report(PM, "Take 2 is in.", files=[path], needs="Say whether take 2 is the one")
        self.assertEqual(owner_api.maker_of(self.s, path)[0], DESIGNER)
        self.assertEqual(self.to_of(owner_api.pin_note(self.s, self.vault, path, "Hold it longer", {})), [DESIGNER])

    def test_a_maker_outside_the_room_gets_the_note_in_their_report_thread(self):
        path = self._reported_take()
        self.s.robin_room(self.room, {"members": [PM, WRITER]})
        report = [e for e in self.store.tables["thread_entries"].values() if e["kind"] == "report"][0]
        for to in (None, DESIGNER):
            entry = owner_api.pin_note(self.s, self.vault, path, "Hold it longer", {}, to=to)
            self.assertEqual((entry["thread"], self.to_of(entry)), (report["thread"], [DESIGNER]))

    def test_a_file_outside_any_project_still_reaches_its_maker(self):
        take = self.vault / "Exploration" / "sketch.png"
        take.parent.mkdir(parents=True)
        take.write_bytes(b"png")
        self.s.update(DESIGNER, grant=["Exploration"])
        self.s.report(DESIGNER, "A sketch.", files=["Exploration/sketch.png"])
        entry = owner_api.pin_note(self.s, self.vault, "Exploration/sketch.png", "Nice", {}, to=DESIGNER)
        self.assertEqual(self.to_of(entry), [DESIGNER])
        with self.assertRaises(studio_mod.ToolError):
            owner_api.pin_note(self.s, self.vault, "Exploration/sketch.png", "Nice", {}, to=WRITER)

    def test_a_note_to_someone_chosen_goes_to_the_project_room_and_brings_them_in(self):
        wip = self.vault / "Projects" / "Night Ferry" / "WIP" / "unreported.png"
        wip.parent.mkdir(parents=True)
        wip.write_bytes(b"png")
        path = "Projects/Night Ferry/WIP/unreported.png"
        self.s.robin_room(self.room, {"members": [PM, DESIGNER]})
        entry = owner_api.pin_note(self.s, self.vault, path, "Who made this?", {}, to=WRITER)
        self.assertEqual((entry["thread"], self.to_of(entry)), (self.room, [WRITER]))
        self.assertIn(WRITER, self.s.book.thread(self.room)["participants"], "they joined the room first")
        with self.assertRaises(studio_mod.ToolError):
            owner_api.pin_note(self.s, self.vault, path, "Who made this?", {}, to=OTHER)
        plain = owner_api.pin_note(self.s, self.vault, path, "Who made this?", {})
        self.assertEqual(self.to_of(plain), [PM], "without to, it goes to the room's lead")

    def test_a_held_agent_says_why(self):
        self.s.robin_hold(DESIGNER)
        self.s.update(WRITER, paused="12 turns in 10 minutes")
        self.s.update(PM, held_uncertain=True)
        agents = {a["id"]: a for a in owner_api.state(self.s)["agents"]}
        self.assertEqual((agents[DESIGNER]["hold"], agents[WRITER]["hold"], agents[PM]["hold"], agents[MAIN]["hold"]),
                         ("robin", "budget", "review", None))

if __name__ == "__main__":
    unittest.main()
