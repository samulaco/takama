"""Comments on files: the store, finding a passage again, the review message and who gets it."""
import os
import tempfile
import unittest
from pathlib import Path

from work import annotations as ann
import test_viewer
from agents import delivery
from server import owner_notes
from studio import studio as studio_mod
from core import threads
from work import viewer as viewer_mod
from core.coordination_store import CoordinationStore
from core.turns import TurnReceipts
from host_case import fake_mailroom, only_own_tests

MAIN, PM, DESIGNER = "agt_main", "agt_pm01", "agt_designer"
ROBIN = studio_mod.ROBIN
DOC = "Projects/Night Ferry/Notes/Brief.md"
POSTER = "Projects/Night Ferry/WIP/poster.png"
CLIP = "Projects/Night Ferry/WIP/clip.mp4"


def text_anchor(text, start, end):
    """The anchor the page makes for ``text[start:end]``: quote, prefix, suffix and a position hint."""
    start, end = max(0, int(start)), min(len(text), int(end))
    return {"quote": text[start:end][:ann.MAX_QUOTE], "prefix": text[max(0, start - ann.MAX_CONTEXT):start],
            "suffix": text[end:end + ann.MAX_CONTEXT], "position": start}


class NoProvider:
    synchronous = False

    def status(self, session):
        raise AssertionError("no delivery in these tests")


# -- finding a passage -----------------------------------------------------------------------------

class Locate(unittest.TestCase):
    TEXT = "The ferry leaves at dusk. The ferry returns at dawn. Everyone waits for the ferry."

    def anchor_at(self, text, quote, nth=0):
        start = -1
        for _ in range(nth + 1):
            start = text.index(quote, start + 1)
        return text_anchor(text, start, start + len(quote)), start

    def test_a_repeated_phrase_is_told_apart_by_its_prefix_and_suffix(self):
        anchor, start = self.anchor_at(self.TEXT, "ferry", 1)
        self.assertEqual(ann.locate(anchor, self.TEXT), (start, start + 5))
        grown = "A new paragraph went in here first. " * 3 + self.TEXT
        found = ann.locate(anchor, grown)
        self.assertEqual(grown[found[0]:found[1]], "ferry")
        self.assertTrue(grown[:found[0]].endswith(anchor["prefix"]))
        self.assertTrue(grown[found[1]:].startswith(anchor["suffix"]))

    def test_an_edited_prefix_falls_back_to_the_quote_nearest_the_position(self):
        anchor, start = self.anchor_at(self.TEXT, "ferry", 1)
        edited = self.TEXT.replace("The ferry leaves at dusk.", "The boat leaves at dusk, sadly.")
        found = ann.locate({**anchor, "prefix": "gone before it", "suffix": "gone after it"}, edited)
        self.assertIsNotNone(found)
        want = min((i for i in range(len(edited)) if edited.startswith("ferry", i)), key=lambda i: abs(i - start))
        self.assertEqual(found[0], want)

    def test_a_deleted_passage_is_lost(self):
        anchor, _ = self.anchor_at(self.TEXT, "returns at dawn")
        self.assertIsNone(ann.locate(anchor, self.TEXT.replace("returns at dawn", "stays in port")))
        self.assertIsNone(ann.locate(anchor, ""))

    def test_no_fuzzy_matching(self):
        anchor, _ = self.anchor_at(self.TEXT, "returns at dawn")
        self.assertIsNone(ann.locate(anchor, self.TEXT.replace("returns", "return")))

    def test_the_first_of_two_equal_candidates_wins_and_empty_context_is_fine(self):
        found = ann.locate({"quote": "ferry", "prefix": "", "suffix": "", "position": 0}, self.TEXT)
        self.assertEqual(found, (4, 9))


class Reviews(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = Path(os.path.realpath(self.tmp.name))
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
        self.s.register(DESIGNER, name="Wide Maker", role="worker", world="ferry", provider="fake", session="d",
                        parent=PM)
        self.room = self.s.project_room("ferry")
        self.files = {
            DOC: "---\ntype: note\n---\n\n# Brief\n\nThe ferry leaves at dusk. The ferry returns at dawn.\n",
            POSTER: "png-bytes", CLIP: "mp4-bytes",
            "Projects/Other/Notes/Elsewhere.md": "Elsewhere.\n",
            "Decisions/Secret.md": "protected", "Me/Me.md": "private", "Projects/Night Ferry/.hidden/x.md": "x",
        }
        for rel, text in self.files.items():
            path = self.vault / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.viewer = viewer_mod.Viewer(self.vault)
        self.book = ann.Book(self.store)

    def tearDown(self):
        self.tmp.cleanup()

    def say(self, path, quote, text, nth=0):
        body = self.files[path]
        start = -1
        for _ in range(nth + 1):
            start = body.index(quote, start + 1)
        anchor = {"kind": "text", **text_anchor(body, start, start + len(quote))}
        return owner_notes.add(self.s, self.viewer, path, anchor, text)["comment"]

    def listed(self, path, plain=None):
        return owner_notes.listing(self.s, self.viewer, path, plain)

    # -- the store ---------------------------------------------------------------------------------

    def test_a_draft_is_kept_with_its_anchor_and_the_files_version(self):
        c = self.say(DOC, "returns at dawn", "Say which dawn.")
        self.assertEqual((c["kind"], c["status"], c["author"], c["n"], c["sent"], c["batch"]),
                         ("text", "draft", "robin", 1, None, None))
        self.assertEqual(c["anchor"]["quote"], "returns at dawn")
        self.assertTrue(c["anchor"]["prefix"].endswith("The ferry "))
        self.assertEqual(c["hash"], ann.content_hash(self.vault / DOC))
        self.assertIn(c["id"], self.store.tables["annotations"], "committed like the other tables")

    def test_the_list_numbers_in_order_and_numbers_do_not_move_when_one_is_deleted(self):
        a = self.say(DOC, "leaves at dusk", "one")
        b = self.say(DOC, "returns at dawn", "two")
        owner_notes.delete(self.s, a["id"])
        c = self.say(DOC, "Brief", "three")
        self.assertEqual([x["n"] for x in self.listed(DOC)["comments"]], [2, 3])
        self.assertEqual((b["n"], c["n"]), (2, 3))

    def test_edit_and_delete_are_for_drafts_only(self):
        c = self.say(DOC, "Brief", "first")
        self.assertEqual(owner_notes.edit(self.s, c["id"], "better")["comment"]["text"], "better")
        owner_notes.send(self.s, self.vault, self.viewer, [DOC])
        for call in (lambda: owner_notes.edit(self.s, c["id"], "again"),
                     lambda: owner_notes.delete(self.s, c["id"])):
            with self.assertRaises(studio_mod.ToolError):
                call()

    def test_resolving_is_for_sent_comments_and_toggles(self):
        c = self.say(DOC, "Brief", "first")
        with self.assertRaises(studio_mod.ToolError):
            owner_notes.resolve(self.s, c["id"], True)
        owner_notes.send(self.s, self.vault, self.viewer, [DOC])
        self.assertEqual(owner_notes.resolve(self.s, c["id"], True)["comment"]["status"], "resolved")
        self.assertEqual(owner_notes.resolve(self.s, c["id"], False)["comment"]["status"], "sent")

    def test_bad_comments_are_refused(self):
        with self.assertRaises(studio_mod.ToolError):
            owner_notes.add(self.s, self.viewer, DOC, {"kind": "text", "quote": "Brief"}, "   ")
        with self.assertRaises(studio_mod.ToolError):
            owner_notes.add(self.s, self.viewer, DOC, {"kind": "text", "quote": "  "}, "x")
        with self.assertRaises(studio_mod.ToolError):
            owner_notes.add(self.s, self.viewer, DOC, {"kind": "pin", "x": .1, "y": .1}, "x")
        with self.assertRaises(studio_mod.ToolError):
            owner_notes.add(self.s, self.viewer, POSTER, {"kind": "region", "x": .8, "y": .1, "w": .5, "h": .1}, "x")
        with self.assertRaises(studio_mod.ToolError):
            owner_notes.add(self.s, self.viewer, POSTER, {"kind": "pin", "x": 2, "y": .1}, "x")
        with self.assertRaises(studio_mod.ToolError):
            owner_notes.add(self.s, self.viewer, CLIP, {"kind": "text", "quote": "x"}, "x")
        with self.assertRaises(studio_mod.ToolError):
            owner_notes.edit(self.s, "ann_nope", "x")

    def test_paths_outside_the_vault_or_private_or_protected_are_refused(self):
        for path in ("../outside.md", "/etc/hosts", "Me/Me.md", "Decisions/Secret.md", "Projects/Night Ferry/.hidden/x.md",
                     "me/Me.md", "Projects/Night Ferry/missing.md"):
            with self.assertRaises(studio_mod.ToolError, msg=path):
                owner_notes.add(self.s, self.viewer, path, {"kind": "file"}, "x")
            with self.assertRaises(studio_mod.ToolError, msg=path):
                owner_notes.listing(self.s, self.viewer, path)
            with self.assertRaises(studio_mod.ToolError, msg=path):
                owner_notes.send(self.s, self.vault, self.viewer, [path])
        self.assertEqual(self.store.tables.get("annotations", {}), {})

    # -- places in a list --------------------------------------------------------------------------

    def test_listing_places_comments_in_the_current_text_and_marks_lost_ones(self):
        keep = self.say(DOC, "leaves at dusk", "keep")
        gone = self.say(DOC, "returns at dawn", "gone")
        path = self.vault / DOC
        path.write_text(path.read_text().replace("returns at dawn", "stays in port"))
        by_id = {c["id"]: c for c in self.listed(DOC)["comments"]}
        self.assertEqual(by_id[keep["id"]]["status"], "draft")
        self.assertIsNotNone(by_id[keep["id"]]["range"])
        self.assertEqual((by_id[gone["id"]]["status"], by_id[gone["id"]]["range"]), ("lost", None))
        self.assertEqual(by_id[gone["id"]]["anchor"]["quote"], "returns at dawn", "its old quote is still shown")
        self.assertFalse(by_id[keep["id"]]["current"], "made on an earlier version of the file")
        path.write_text(path.read_text().replace("stays in port", "returns at dawn"))
        self.assertEqual({c["id"]: c["status"] for c in self.listed(DOC)["comments"]}[gone["id"]], "draft", "found again")

    def test_the_page_can_say_which_text_it_measured(self):
        c = self.say(DOC, "leaves at dusk", "x")
        rendered = "Brief The ferry leaves at dusk."
        listed = self.listed(DOC, rendered)["comments"][0]
        self.assertEqual(rendered[listed["range"][0]:listed["range"][1]], "leaves at dusk")
        self.assertEqual(c["id"], listed["id"])

    def test_image_comments_are_kept_and_listed_with_their_boxes(self):
        pin = owner_notes.add(self.s, self.viewer, POSTER, {"kind": "pin", "x": .3, "y": .6}, "Too dark")["comment"]
        box = owner_notes.add(self.s, self.viewer, POSTER, {"kind": "region", "x": .12, "y": .55, "w": .28, "h": .25},
                                       "Move this")["comment"]
        listed = self.listed(POSTER)
        self.assertEqual([(c["kind"], c["n"]) for c in listed["comments"]], [("pin", 1), ("region", 2)])
        self.assertEqual(box["anchor"], {"x": .12, "y": .55, "w": .28, "h": .25})
        self.assertEqual(pin["anchor"], {"x": .3, "y": .6})

    # -- the message -------------------------------------------------------------------------------

    def test_the_review_message_is_plain_numbered_and_names_what_each_comment_is_on(self):
        owner_notes.add(self.s, self.viewer, POSTER, {"kind": "region", "x": .12, "y": .55, "w": .28, "h": .25},
                                 "Brighter.")
        owner_notes.add(self.s, self.viewer, POSTER, {"kind": "pin", "x": .9, "y": .1}, "A hair here\nsecond line.")
        owner_notes.add(self.s, self.viewer, POSTER, {"kind": "file"}, "Overall: warmer.")
        records = self.book.for_path(POSTER)
        text = ann.review_message(POSTER, records)
        self.assertEqual(text.splitlines(), [
            "Review of `" + POSTER + "` — 3 comments",
            "1. On the image, a box at bottom-left (x 12–40%, y 55–80%): Brighter.",
            "2. On the image, a pin at top-right (x 90%, y 10%): A hair here",
            "   second line.",
            "3. On the whole file: Overall: warmer."])

    def test_a_text_comment_line_quotes_the_words_and_what_comes_before_them(self):
        c = self.say(DOC, "returns at dawn", "Which dawn?")
        line = ann.review_message(DOC, [c]).splitlines()
        self.assertEqual(line[0], "Review of `" + DOC + "` — 1 comment")
        self.assertEqual(line[1], "1. On “returns at dawn” (after “…eaves at dusk. The ferry”): Which dawn?")

    # -- sending -----------------------------------------------------------------------------------

    def report_poster(self):
        self.s.update(DESIGNER, grant=["Projects/Night Ferry/WIP"])
        self.s.report(DESIGNER, "Poster is ready.", files=[POSTER])

    def test_send_goes_to_the_files_maker_as_one_message_and_marks_the_batch(self):
        self.report_poster()
        owner_notes.add(self.s, self.viewer, POSTER, {"kind": "pin", "x": .3, "y": .6}, "Too dark")
        owner_notes.add(self.s, self.viewer, POSTER, {"kind": "file"}, "Warmer overall")
        before = len([e for e in self.store.tables["thread_entries"].values() if e["from"] == ROBIN])
        result = owner_notes.send(self.s, self.vault, self.viewer, [POSTER])
        entries = [e for e in self.store.tables["thread_entries"].values() if e["from"] == ROBIN]
        self.assertEqual(len(entries), before + 1, "one message, not one per comment")
        entry = max(entries, key=lambda e: e["at"])
        self.assertEqual(entry["to"], [DESIGNER])
        self.assertEqual(result["to_names"], ["Wide Maker"])
        self.assertEqual((result["count"], len(result["messages"])), (2, 1))
        self.assertIn("Review of `" + POSTER + "` — 2 comments", entry["text"])
        self.assertIn("2. On the whole file: Warmer overall", entry["text"])
        sent = self.book.for_path(POSTER)
        self.assertEqual({c["status"] for c in sent}, {"sent"})
        self.assertEqual({c["batch"] for c in sent}, {result["batch"]})
        self.assertTrue(all(c["sent"] for c in sent))
        with self.assertRaises(studio_mod.ToolError):
            owner_notes.send(self.s, self.vault, self.viewer, [POSTER])

    def test_without_a_maker_the_project_lead_gets_it_in_the_room(self):
        self.say(DOC, "Brief", "Rename this.")
        result = owner_notes.send(self.s, self.vault, self.viewer, [DOC])
        entry = max((e for e in self.store.tables["thread_entries"].values() if e["from"] == ROBIN), key=lambda e: e["at"])
        self.assertEqual((entry["thread"], entry["to"]), (self.room, [PM]))
        self.assertEqual(result["to_names"], ["PM"])
        self.assertEqual(entry["about"]["quote"], "Brief", "the first comment's place travels as the entry's anchor")

    def test_a_chosen_recipient_is_used_only_when_no_maker_is_recorded(self):
        self.say(DOC, "Brief", "Rename this.")
        result = owner_notes.send(self.s, self.vault, self.viewer, [DOC], to=DESIGNER)
        self.assertEqual(result["to"], [DESIGNER])

    def test_files_with_different_makers_make_one_message_each_under_one_batch(self):
        self.report_poster()
        self.say(DOC, "Brief", "Rename this.")
        owner_notes.add(self.s, self.viewer, POSTER, {"kind": "file"}, "Warmer")
        result = owner_notes.send(self.s, self.vault, self.viewer, [DOC, POSTER])
        self.assertEqual(len(result["messages"]), 2)
        self.assertEqual(sorted(result["to"]), sorted([DESIGNER, PM]))
        self.assertEqual({c["batch"] for c in self.book.all().values()}, {result["batch"]})

    def test_a_review_stays_inside_one_project(self):
        self.say(DOC, "Brief", "x")
        other = "Projects/Other/Notes/Elsewhere.md"
        self.files[other] = "Elsewhere.\n"
        owner_notes.add(self.s, self.viewer, other, {"kind": "file"}, "y")
        with self.assertRaises(studio_mod.ToolError):
            owner_notes.send(self.s, self.vault, self.viewer, [DOC, other])
        self.assertEqual({c["status"] for c in self.book.all().values()}, {"draft"}, "nothing went out")

    def test_a_lost_draft_is_still_sent_and_says_so(self):
        self.say(DOC, "returns at dawn", "Which dawn?")
        path = self.vault / DOC
        path.write_text(path.read_text().replace("returns at dawn", "stays in port"))
        owner_notes.send(self.s, self.vault, self.viewer, [DOC])
        entry = max((e for e in self.store.tables["thread_entries"].values() if e["from"] == ROBIN), key=lambda e: e["at"])
        self.assertIn("“returns at dawn”", entry["text"])
        self.assertIn("(that passage has since changed or gone)", entry["text"])

    def test_nothing_is_sent_to_a_project_with_no_one_to_get_it(self):
        other = "Projects/Other/Notes/Elsewhere.md"
        owner_notes.add(self.s, self.viewer, other, {"kind": "file"}, "y")
        with self.assertRaises(studio_mod.ToolError):
            owner_notes.send(self.s, self.vault, self.viewer, [other])
        self.assertEqual({c["status"] for c in self.book.all().values()}, {"draft"})

    def test_notes_for_a_maker_that_stopped_go_to_the_lead_who_is_told_whose_file_it_is(self):
        self.report_poster()
        for change in ({"failed": "boom"}, {"failed": None, "retired": True}):
            self.s.update(DESIGNER, **change)
            owner_notes.add(self.s, self.viewer, POSTER, {"kind": "file"}, "Warmer overall")
            result = owner_notes.send(self.s, self.vault, self.viewer, [POSTER])
            entry = self.last()
            self.assertEqual((entry["thread"], entry["to"], result["to_names"]), (self.room, [PM], ["PM"]))
            self.assertIn("(Wide Maker made this file and has stopped, so this comes to you.)", entry["text"])
        notes = owner_notes.tool(self.s, PM, {})["notes"]
        self.assertEqual([(n["on"], n["to_you"]) for n in notes], [(POSTER, True), (POSTER, True)])

    def test_with_no_lead_to_take_them_the_notes_stay_drafts(self):
        self.report_poster()
        self.say(DOC, "Brief", "Rename this.")
        owner_notes.add(self.s, self.viewer, POSTER, {"kind": "file"}, "Warmer overall")
        self.s.update(DESIGNER, failed="boom")
        self.s.update(PM, failed="boom")
        before = len(self.store.tables["thread_entries"])
        with self.assertRaisesRegex(studio_mod.Conflict, "Wide Maker made this file and has stopped"):
            owner_notes.send(self.s, self.vault, self.viewer, [POSTER])
        with self.assertRaisesRegex(studio_mod.Conflict, "stopped"):
            owner_notes.send(self.s, self.vault, self.viewer, [POSTER, DOC])
        self.assertEqual(len(self.store.tables["thread_entries"]), before, "nothing went out, to nobody")
        self.assertEqual({c["status"] for c in self.book.all().values()}, {"draft"})

    def test_nothing_is_sent_to_a_lead_that_an_error_stopped(self):
        self.say(DOC, "Brief", "Rename this.")
        self.s.update(PM, failed="boom")
        for send in (lambda: owner_notes.send(self.s, self.vault, self.viewer, [DOC]),
                     lambda: owner_notes.send(self.s, self.vault, self.viewer, [DOC], to=PM)):
            with self.assertRaisesRegex(studio_mod.Conflict, "PM (stopped after an error|has stopped)"):
                send()
        self.assertEqual({c["status"] for c in self.book.all().values()}, {"draft"})
        self.s.update(PM, failed=None)
        self.assertEqual(owner_notes.send(self.s, self.vault, self.viewer, [DOC])["to"], [PM])

    def test_an_answer_on_a_note_whose_reader_stopped_goes_to_the_lead_who_has_it_from_then_on(self):
        self.report_poster()
        note = owner_notes.add(self.s, self.viewer, POSTER, {"kind": "file"}, "Warmer overall")["comment"]
        owner_notes.send(self.s, self.vault, self.viewer, [POSTER])
        self.assertEqual(self.book.get(note["id"])["to"], [DESIGNER])
        self.s.update(DESIGNER, failed="boom")
        back = owner_notes.reply(self.s, self.vault, note["id"], "And brighter")["comment"]
        self.assertEqual((self.last()["to"], back["to"], back["to_names"]), ([PM], [PM], ["PM"]))
        self.assertIn("And brighter", self.last()["text"])

    def test_words_the_page_shows_without_their_marks_are_not_called_changed(self):
        page, path = "See the ferry and the poster.", self.vault / DOC
        path.write_text("# Brief\n\nSee [the ferry](x.md) and **the poster**.\n")
        anchor = {"kind": "text", **text_anchor(page, 0, len(page) - 1)}
        note = owner_notes.add(self.s, self.viewer, DOC, anchor, "Shorter")["comment"]
        path.write_text(path.read_text() + "\nMore.\n")
        owner_notes.send(self.s, self.vault, self.viewer, [DOC])
        self.assertFalse(self.book.get(note["id"])["lost"])
        self.assertNotIn("changed or gone", self.last()["text"])

    # -- on a board and on a page ------------------------------------------------------------------

    def board(self):
        self.store.commit({"space_heads": {"ferry": 1}, "space_frames": {"ferry:1": {"revision": 1, "at": "", "count": 1, "order": ["b1"],
                          "changed": {"b1": {"id": "b1", "kind": "file", "path": POSTER, "x": 0, "y": 0, "w": 200, "h": 100}}}}})
        return "board:ferry"

    def last(self):
        return max((e for e in self.store.tables["thread_entries"].values() if e["from"] == ROBIN), key=lambda e: (e["at"], e["seq"]))

    def test_a_note_on_a_board_names_the_picture_it_is_on_and_goes_to_the_lead(self):
        on = self.board()
        made = owner_notes.add(self.s, self.viewer, on, {"kind": "board", "x": 20, "y": 40, "node": "b1", "u": .1, "v": .4}, "Warmer here")["comment"]
        owner_notes.add(self.s, self.viewer, on, {"kind": "board", "x": 900, "y": -40.26}, "Put the second light here")
        self.assertEqual((made["world"], made["anchor"]["path"]), ("ferry", POSTER))
        result = owner_notes.send(self.s, self.vault, self.viewer, [on])
        text = self.last()["text"]
        self.assertEqual(result["to"], [PM])
        self.assertIn("Notes on the board “Canvas” of Night Ferry (`board:ferry`) — 2 comments", text)
        self.assertIn("at left (x 10%, y 40%), `" + POSTER + "`: Warmer here", text)
        self.assertIn("2. On an empty place (x 900, y -40): Put the second light here", text)

    def test_one_agent_gets_its_boards_and_files_in_one_message(self):
        self.say(DOC, "Brief", "Rename this.")
        owner_notes.add(self.s, self.viewer, self.board(), {"kind": "board", "x": 1, "y": 2}, "Move this")
        result = owner_notes.send(self.s, self.vault, self.viewer, [DOC, "board:ferry"])
        self.assertEqual([m["count"] for m in result["messages"]], [2])

    def test_a_board_that_is_not_there_is_refused(self):
        for path in ("board:nowhere", "board:ferry/c9", "board:"):
            with self.assertRaises(studio_mod.ToolError, msg=path):
                owner_notes.add(self.s, self.viewer, path, {"kind": "board", "x": 1, "y": 1}, "x")
        with self.assertRaises(studio_mod.ToolError):
            owner_notes.add(self.s, self.viewer, self.board(), {"kind": "board", "x": "1", "y": 1}, "x")

    def test_a_note_on_a_page_says_which_words_it_is_beside(self):
        page = "Projects/Night Ferry/WIP/menu.html"
        (self.vault / page).write_text("<h1>Order online</h1>")
        made = owner_notes.add(self.s, self.viewer, page, {"kind": "page", "x": .4, "y": .23, "words": " Order \n online "}, "Bigger")["comment"]
        self.assertEqual(ann.describe(made), "On the page, at “Order online” (x 40%, y 23% down)")

    # -- answers -----------------------------------------------------------------------------------

    def sent(self):
        note = self.say(DOC, "Brief", "Rename this.")
        owner_notes.send(self.s, self.vault, self.viewer, [DOC])
        return note

    def test_an_agent_lists_the_notes_that_wait_and_answers_one(self):
        self.say(DOC, "dusk", "A draft nobody was sent")
        self.assertEqual(owner_notes.tool(self.s, PM, {}), {"waiting": 0, "notes": []})
        owner_notes.send(self.s, self.vault, self.viewer, [DOC])
        waiting = owner_notes.tool(self.s, PM, {})["notes"]
        self.assertEqual([(w["on"], w["n"], w["to_you"]) for w in waiting], [(DOC, 1, True)])
        owner_notes.tool(self.s, PM, {"on": DOC, "n": 1, "text": "Now it says nightfall", "file": DOC})
        self.assertEqual(owner_notes.tool(self.s, PM, {})["waiting"], 0)
        shown = owner_notes.project(self.s, self.viewer, "ferry")["notes"][0]
        self.assertEqual((shown["status"], shown["replies"][0]["name"], shown["replies"][0]["file"]), ("answered", "PM", DOC))
        self.assertEqual(ann.counts(self.store), {"ferry": {"draft": 0, "sent": 0, "answered": 1}})

    def test_another_projects_agent_and_a_draft_are_refused(self):
        self.sent()
        self.s.register("agt_else", name="Else", role="pm", world="other", provider="fake", session="e", parent=MAIN)
        self.assertEqual(owner_notes.tool(self.s, "agt_else", {})["waiting"], 0)
        with self.assertRaises(studio_mod.ToolError):
            owner_notes.tool(self.s, "agt_else", {"on": DOC, "n": 1, "text": "mine now"})
        self.say(DOC, "dawn", "still a draft")
        with self.assertRaises(studio_mod.ToolError):
            owner_notes.tool(self.s, PM, {"on": DOC, "n": 2, "text": "early"})
        for bad in ({"on": DOC, "n": 9, "text": "x"}, {"on": DOC, "text": "x"}, {"on": DOC, "n": 1, "text": " "},
                    {"on": DOC, "n": 1, "text": "x", "file": "Projects/Night Ferry/none.png"}):
            with self.assertRaises(studio_mod.ToolError, msg=str(bad)):
                owner_notes.tool(self.s, PM, bad)

    def test_the_owners_answer_reaches_who_has_the_note_and_opens_it_again(self):
        note = self.sent()
        owner_notes.tool(self.s, PM, {"on": DOC, "n": 1, "text": "Done"})
        back = owner_notes.reply(self.s, self.vault, note["id"], "Shorter still")["comment"]
        self.assertEqual((back["status"], [r["name"] for r in back["replies"]]), ("sent", ["PM", "You"]))
        self.assertEqual(self.last()["to"], [PM])
        self.assertIn("About note 1 on `" + DOC + "` (“Rename this.”): Shorter still", self.last()["text"])

    def test_only_the_owner_closes_a_note_and_opening_it_shows_the_answer_again(self):
        note = self.sent()
        owner_notes.tool(self.s, PM, {"on": DOC, "n": 1, "text": "Done"})
        self.assertEqual(owner_notes.resolve(self.s, note["id"], True)["comment"]["status"], "resolved")
        self.assertEqual(ann.counts(self.store), {})
        self.assertEqual(owner_notes.resolve(self.s, note["id"], False)["comment"]["status"], "answered")

    def test_actions_route_through_one_entry_point(self):
        made = owner_notes.action(self.s, self.vault, self.viewer, "annotate",
                                           {"path": DOC, "anchor": {"kind": "file"}, "text": "hello"})["comment"]
        listed = owner_notes.action(self.s, self.vault, self.viewer, "annotations", {"path": DOC})
        self.assertEqual(listed["comments"][0]["id"], made["id"])
        for name in owner_notes.ACTIONS:
            self.assertIn(name, __import__("host").OWNER_STUDIO_ACTIONS)
        with self.assertRaises(studio_mod.ToolError):
            owner_notes.action(self.s, self.vault, None, "annotations", {"path": DOC})


# -- through the owner's routes --------------------------------------------------------------------

@only_own_tests
class ThroughRobinApi(test_viewer.ViewerThroughRobinApi):
    """The routes, with the owner's token and a throwaway host."""

    def test_comment_routes_need_robins_token_and_round_trip(self):
        path = "Projects/Night Ferry/Notes/Lookdev.md"
        status, _ = self.call("POST", "/api/owner/annotations", {"path": path}, token=None)
        self.assertEqual(status, 401)
        status, _ = self.call("POST", "/api/owner/annotations", {"path": path}, token=self.tokens.issue("agt_worker"))
        self.assertEqual(status, 401, "a seat cannot read or write Robin's drafts")
        status, data = self.call("POST", "/api/owner/annotate", {"path": path, "text": "Warmer?",
                                                                 "anchor": {"kind": "text", "quote": "Warm", "position": 11}})
        self.assertEqual(status, 200, data)
        ann_id = data["result"]["comment"]["id"]
        status, data = self.call("POST", "/api/owner/annotation_edit", {"id": ann_id, "text": "Cooler?"})
        self.assertEqual(data["result"]["comment"]["text"], "Cooler?")
        status, data = self.call("POST", "/api/owner/annotations", {"path": path})
        self.assertEqual([c["text"] for c in data["result"]["comments"]], ["Cooler?"])
        self.assertEqual(data["result"]["comments"][0]["range"], [11, 15])
        status, data = self.call("POST", "/api/owner/annotation_delete", {"id": ann_id})
        self.assertEqual(status, 200)
        status, data = self.call("POST", "/api/owner/annotations", {"path": "Me/Me.md"})
        self.assertEqual(status, 400)
        status, data = self.call("POST", "/api/owner/send_review", {"paths": [path]})
        self.assertEqual(status, 400, "nothing to send")


if __name__ == "__main__":
    unittest.main()
