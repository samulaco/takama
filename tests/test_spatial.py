"""Exercise journal recovery, cross-seat boundaries and the real loopback API on a temporary vault."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from tables import spatial
from studio import studio
import takama_mcp
import test_owner_api as fixtures
from core import threads
from work import viewer
from core.coordination_store import CoordinationStore


def node(key="n", kind="note", **attrs):
    return dict({"id": key, "kind": kind, "x": -2.5, "y": 3, "w": 230, "h": 150}, **attrs)


class SpaceTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.open_store()
        self.viewer = viewer.Viewer(self.root)
        for world in ["w", "q"]:
            path = self.root / "Projects" / world
            path.mkdir(parents=True)
            self.s.add_world(world, path)
        self.s.register("a", name="A", role="pm", world="w", provider="fake")
        self.s.register("b", name="B", role="worker", world="q", provider="fake")
        self.s.register("m", name="M", role="main", world="desk", provider="fake")

    def open_store(self):
        self.store = CoordinationStore(self.root / "state")
        self.addCleanup(self.store.close)
        self.s = studio.Studio(self.store, threads.ThreadBook(self.store), None, None, vault=self.root)

    def save(self, rev, nodes, world="w"):
        return spatial.owner_write(self.s, {"world": world, "revision": rev, "nodes": nodes})

    def call(self, name, caller="a", **args):
        return spatial.tool(self.s, self.viewer, caller, name, args)

    # -- playback and lineage ----------------------------------------------------------------------

    def test_a_board_can_be_played_back(self):
        n = lambda i, **k: {"id": i, "kind": "note", "x": 0, "y": 0, "w": 200, "h": 120, "text": i, **k}
        boards = [[n("a")], [n("a"), n("b")], [n("b"), n("a", x=40)], [n("b")]]
        for i, nodes in enumerate(boards):
            spatial.owner_write(self.s, {"world": "w", "revision": i, "nodes": nodes})
        self.call("edit_space", note="Added c", ops=[{"op": "add", "kind": "note", "text": "c"}])
        past = spatial.owner_write(self.s, {"world": "w", "past": True})
        now, seen = {x["id"]: x for x in past["start"]}, []
        for step in past["steps"]:
            now.update({x["id"]: x for x in step["changed"]})
            if "order" in step:
                now = {k: now[k] for k in step["order"]}
            seen.append(list(now.values()))
        self.assertEqual(seen[:4], boards)
        self.assertEqual(seen[4], spatial.owner_read(self.s, "w")["nodes"])
        self.assertEqual((past["steps"][4]["by"], past["steps"][4]["note"]), ("a", "Added c"))
        self.assertEqual(spatial.owner_read(self.s, "w")["revision"], 5)

    def test_a_piece_names_what_it_grew_from(self):
        first = self.call("edit_space", note="A", ops=[{"op": "add", "id": "lamp", "kind": "note", "text": "Lamp"}])["ids"]["lamp"]
        out = self.call("edit_space", note="B", ops=[
            {"op": "add", "id": "warm", "kind": "note", "text": "Warm"},
            {"op": "add", "id": "both", "kind": "note", "text": "Both", "grew_from": [first, "warm", first]}])["ids"]
        board = {n["id"]: n for n in spatial.owner_read(self.s, "w")["nodes"]}
        self.assertEqual(board[out["both"]]["grew"], [first, out["warm"]])
        for bad in ({"op": "add", "kind": "note", "text": "x", "grew_from": ["gone"]}, {"op": "add", "kind": "note", "text": "x", "grew_from": []},
                    {"op": "set", "id": out["both"], "grew_from": [first]}):
            with self.assertRaises(studio.ToolError, msg=str(bad)):
                self.call("edit_space", note="C", ops=[bad])

    # -- another way -------------------------------------------------------------------------------

    def ways(self):
        n = lambda i, **k: {"id": i, "kind": "note", "x": 0, "y": 0, "w": 200, "h": 120, "text": i, **k}
        point = {"id": "p", "kind": "callout", "x": 0, "y": 200, "w": 200, "h": 100, "text": "Open on the dark", "stance": "differs",
                 "by": "a", "anchor": {"id": "lamp", "u": .5, "v": .5}}
        rev = spatial.owner_read(self.s, "w")["revision"]
        spatial.owner_write(self.s, {"world": "w", "revision": rev, "nodes": [n("lamp"), n("boat"), point]})
        return spatial.owner_write(self.s, {"world": "w", "canvas": {"id": "w", "way": "p", "name": "The dark first"}}), n

    def test_another_way_is_tried_beside_the_first_and_taken(self):
        way, n = self.ways()
        self.assertEqual((way["board"], [x["id"] for x in way["nodes"]]), ("w/c2", ["lamp", "boat", "p"]))
        self.assertEqual(way["canvases"][1]["from"]["text"], "Open on the dark")
        with self.assertRaisesRegex(studio.ToolError, "already open"):
            spatial.owner_write(self.s, {"world": "w", "canvas": {"id": "w", "way": "p", "name": "Again"}})
        tried = [{**x, "text": "dark"} if x["id"] == "lamp" else x for x in way["nodes"]]
        spatial.owner_write(self.s, {"world": "w", "board": "w/c2", "revision": way["revision"], "nodes": tried})
        first = spatial.owner_read(self.s, "w")
        self.assertEqual(first["nodes"][0]["text"], "lamp")
        spatial.owner_write(self.s, {"world": "w", "revision": first["revision"], "nodes": first["nodes"] + [n("later")]})
        now = spatial.owner_write(self.s, {"world": "w", "canvas": {"id": "w/c2", "take": True}})
        self.assertEqual({x["id"]: x.get("settled") or x["text"] for x in now["nodes"]},
                         {"lamp": "dark", "boat": "boat", "p": "agreed", "later": "later"})
        self.assertTrue(now["canvases"][1]["closed"])

    def test_a_long_day_on_the_first_canvas_survives_taking_the_other_way(self):
        way, n = self.ways()
        def busy(board, times):
            for _ in range(times):
                now = spatial.owner_read(self.s, "w", board=board)
                spatial.owner_write(self.s, {"world": "w", "board": board, "revision": now["revision"],
                                             "nodes": [x for x in now["nodes"] if x["id"] != board] + [n(board, x=now["revision"] + 1)]})
        busy("w", spatial.HISTORY * 2 + 5)
        tried = [{**x, "text": "dark"} if x["id"] == "lamp" else x for x in way["nodes"]]
        spatial.owner_write(self.s, {"world": "w", "board": "w/c2", "revision": way["revision"], "nodes": tried})
        now = spatial.owner_write(self.s, {"world": "w", "canvas": {"id": "w/c2", "take": True}})
        self.assertEqual({x["id"]: x["text"] for x in now["nodes"]}, {"lamp": "dark", "boat": "boat", "p": "Open on the dark", "w": "w"})

    def test_two_canvases_that_both_moved_far_are_not_joined_blindly(self):
        _, n = self.ways()
        for board in ("w", "w/c2"):
            for _ in range(spatial.HISTORY + 5):
                now = spatial.owner_read(self.s, "w", board=board)
                spatial.owner_write(self.s, {"world": "w", "board": board, "revision": now["revision"],
                                             "nodes": [x for x in now["nodes"] if x["id"] != "busy"] + [n("busy", x=now["revision"] + 1)]})
        before = spatial.owner_read(self.s, "w")["nodes"]
        with self.assertRaisesRegex(studio.ToolError, "changed too much"):
            spatial.owner_write(self.s, {"world": "w", "canvas": {"id": "w/c2", "take": True}})
        self.assertEqual(spatial.owner_read(self.s, "w")["nodes"], before)

    def test_keeping_the_first_way_changes_only_the_answer(self):
        way, _ = self.ways()
        tried = [{**x, "text": "dark"} if x["id"] == "lamp" else x for x in way["nodes"]]
        spatial.owner_write(self.s, {"world": "w", "board": "w/c2", "revision": way["revision"], "nodes": tried})
        now = spatial.owner_write(self.s, {"world": "w", "canvas": {"id": "w/c2", "take": False}})
        self.assertEqual([x.get("settled") or x["text"] for x in now["nodes"]], ["lamp", "boat", "kept"])
        for bad in ({"id": "w/c2", "take": True}, {"id": "w", "take": True}, {"id": "w", "way": "lamp", "name": "x"}, {"id": "w", "way": "p"}):
            with self.assertRaises(studio.ToolError, msg=str(bad)):
                spatial.owner_write(self.s, {"world": "w", "canvas": bad})

    # -- looks and answers -------------------------------------------------------------------------

    def test_where_an_agent_looks_lasts_a_while_and_is_never_stored(self):
        self.assertIsNone(spatial.looking(self.s, "a"))
        spatial.tool(self.s, self.viewer, "a", "read_space", {})
        look = spatial.looking(self.s, "a")
        self.assertEqual((look["board"], look["making"]), ("w", False))
        with mock.patch.object(spatial, "LOOKS", 0):
            self.assertIsNone(spatial.looking(self.s, "a"))
        self.assertNotIn("looks", self.s.store.tables)

    def test_an_answer_can_take_a_position_and_robin_settles_it(self):
        self.s.register("c", name="C", role="worker", world="w", provider="fake")
        made = self.call("edit_space", note="A start", ops=[{"op": "add", "id": "n", "kind": "note", "text": "Cut on the lamp"}])["ids"]["n"]
        with self.assertRaisesRegex(studio.ToolError, "your own"):
            self.call("edit_space", note="Hm", ops=[{"op": "add", "kind": "callout", "on": made, "stance": "differs", "text": "No"}])
        for bad in ({"stance": "likes", "text": "x"}, {"stance": "differs", "text": " "}):
            with self.assertRaises(studio.ToolError):
                self.call("edit_space", "c", note="Hm", ops=[{"op": "add", "kind": "callout", "on": made, **bad}])
        self.call("edit_space", "c", note="Sees it differently",
                  ops=[{"op": "add", "id": "d", "kind": "callout", "on": made, "stance": "differs", "text": "Cut before it."}])
        board = spatial.owner_read(self.s, "w")
        said = next(n for n in board["nodes"] if n["kind"] == "callout")
        self.assertEqual((said["stance"], said["by"], said["color"]), ("differs", "c", "#f0c78a"))
        self.assertEqual(self.call("read_space")["outline"]["about"][0]["callouts"], ["differs: Cut before it."])
        self.save(board["revision"], [{**n, "settled": "agreed"} if n is said else n for n in board["nodes"]])
        seen = self.call("read_space", "c")
        self.assertEqual(next(n for n in seen["nodes"] if n["kind"] == "callout")["settled"], "agreed")
        self.assertIn("(settled)", seen["outline"]["about"][0]["callouts"][0])
        with self.assertRaises(studio.ToolError):
            self.call("edit_space", "c", note="Hm", ops=[{"op": "set", "id": said["id"], "stance": "adds"}])

    # -- revisions ---------------------------------------------------------------------------------

    def test_revisions_prune_replay_and_restore_with_metadata(self):
        for i in range(1, 156):
            data = [node(text=str(i), anchor={"id": "file", "u": .1, "v": .4}), node("c", "chat", thread="t")]
            if i % 3:
                data.append(node("d", "stroke", points=[[0, 0], [1, 1]]))
            if i % 2:
                data.reverse()
            self.save(i - 1, data)
        before = self.store.sequence
        final = self.save(155, data)
        self.assertEqual(before, self.store.sequence)
        self.assertEqual(len(final["history"]), spatial.HISTORY)
        self.assertLessEqual(len(self.store.tables["space_frames"]), 2 * spatial.HISTORY)
        self.store.close()
        self.open_store()
        self.assertEqual(spatial.owner_read(self.s, "w"), final)
        with self.assertRaises(studio.ToolError):
            spatial.owner_write(self.s, {"world": "w", "revision": 155, "restore": 105})
        first = spatial.owner_write(self.s, {"world": "w", "revision": 155, "restore": 106})
        self.assertEqual(first["revision"], 156)
        self.assertEqual(first["nodes"][0]["text"], "106")
        self.assertEqual(first["nodes"][1]["thread"], "t")
        self.assertEqual(first["nodes"][2]["points"], [[0, 0], [1, 1]])

    def test_conflicting_writers_and_invalid_metadata(self):
        for invalid in ([node(), node()], [node(color=float("inf"))], [node(x=None)],
                        [node(meta={"__proto__": 3})], [node(text="\ud800")], [node(h=-1)]):
            with self.assertRaises(studio.ToolError):
                self.save(0, invalid)
        with ThreadPoolExecutor(max_workers=2) as executor:
            writes = [executor.submit(self.save, 0, [node(text=str(i))]) for i in range(2)]
        self.assertEqual(sum(isinstance(w.exception(), studio.Conflict) for w in writes), 1)
        self.assertEqual(spatial.owner_read(self.s, "w")["revision"], 1)

    # -- what a seat sees --------------------------------------------------------------------------

    def test_seats_only_receive_visible_nodes_and_visible_file_references(self):
        for path in ("Projects/w/ok.md", "Projects/q/x.md", "Projects/w/TAKAMA/held/a.md",
                     "Projects/w/sibling/file.md", "Me/secret.md"):
            file = self.root / path
            file.parent.mkdir(exist_ok=True, parents=True)
            file.write_text("private contents")
        (self.root / "Projects/w/link").symlink_to(self.root / "Projects/q/x.md")
        self.store.commit({"launches": {"a": {"agent": "a", "request": {"unseen": ["Projects/w/sibling"]}}}})
        self.save(0, [
            node("yes", "file", path="Projects/w/ok.md", metadata="secret"),
            node("no", "file", path="Projects/q/x.md"),
            node("linked", "file", path="Projects/w/link"),
            node("nested", "callout", anchor={"id": "call"}),
            node("call", "callout", anchor={"id": "no"}),
            node("held", "file", path="Projects/w/TAKAMA/held/a.md"),
            node("other", "file", path="Projects/w/sibling/file.md"),
            node("clip", "clip", source="private"),
            node("chat", "chat", text="secret"),
            node("label", "callout", text="Review", anchor={"id": "yes"}),
        ])
        self.save(0, [node("desk"), node("me", "file", path="Me/secret.md")], "desk")
        out = self.call("read_space")
        self.assertEqual([n["id"] for n in out["nodes"]], ["yes", "label"])
        self.assertNotIn("private contents", str(out))
        self.assertNotIn("secret", str(out))
        self.assertEqual(self.call("read_space", "b")["nodes"], [])
        self.assertEqual(self.call("read_space", "m")["nodes"], [node("desk")])
        with self.assertRaises(studio.ToolError):
            self.call("read_space", world="desk")

    # -- proposals and profiles --------------------------------------------------------------------

    def test_proposals_need_review_and_cannot_execute_or_impersonate(self):
        p = {"title": "Palette", "text": "Try muted colors", "nodes": [
             node(kind="palette", items=["#8899aa", "#7755ff"])]}
        for bad in ({**p, "agent": "b"}, {**p, "nodes": [node(kind="html")]},
                    {**p, "nodes": [node(text="x", onclick="x")]},
                    {**p, "nodes": [node(kind="palette", items=["url(x)", "#ffffff"])]},
                    {**p, "nodes": [node(kind="file", path="Projects/q/x.md")]}):
            with self.assertRaises(studio.ToolError):
                self.call("propose_space", **bad)
        result = self.call("propose_space", **p)
        desk = spatial.owner_read(self.s, "desk")
        self.assertEqual(desk["experiments"][0]["agent"], "a")
        self.assertEqual(spatial.owner_read(self.s, "q")["experiments"], [])
        self.assertEqual(self.call("read_space")["nodes"], [])
        decision = {"experiment": result["id"], "status": "kept"}
        with self.assertRaises(studio.ToolError):
            spatial.owner_write(self.s, {**decision, "world": "q"})
        approved = spatial.owner_write(self.s, {**decision, "world": "w"})
        self.assertEqual(approved["experiments"][0]["status"], "kept")
        self.assertEqual(approved["revision"], 0)
        self.assertEqual(approved["nodes"], [])

    def test_profile_versions_belong_to_seat_across_sessions(self):
        profile = self.call("evolve_identity", form="wave", color="#b1f4fe", taste="Contrast")
        self.s.register("a", name="A", role="pm", world="w", provider="fake", session="second")
        updated = self.call("evolve_identity", practice="Collage")
        self.assertEqual(updated["history"][0]["revision"], profile["revision"])
        self.assertEqual(updated["form"], "wave")
        self.assertEqual(self.call("read_space")["profile"], updated)
        self.assertIsNone(self.call("read_space", "b")["profile"])
        self.assertEqual(spatial.owner_read(self.s, "desk")["profiles"]["a"], updated)
        with self.assertRaises(studio.ToolError):
            self.call("evolve_identity", form="arbitrary")
        suited = self.call("evolve_identity", form="astronaut", suit="#e8e4da", visor="#e8b85c", patch="moon",
                           movement="drift", inspired_by="The ferry's one light")
        self.assertEqual(suited["practice"], "Collage")
        for bad in ({"patch": "skull"}, {"movement": "teleport"}, {"suit": "red"}):
            with self.assertRaises(spatial.ToolError):
                self.call("evolve_identity", **bad)
        self.s.update("a", retired=True)
        with self.assertRaises(studio.ToolError):
            self.call("read_space")


# -- the shared board ------------------------------------------------------------------------------

class SharedBoardTests(SpaceTests):
    """The owner and agents on one board. Inherits the fixture, and runs the base checks again beside these."""

    def edit(self, *ops, caller="a", note="Arranged it"):
        return self.call("edit_space", caller, note=note, ops=list(ops))

    def board(self, world="w"):
        return {n["id"]: n for n in spatial.owner_read(self.s, world)["nodes"]}

    def picture(self, path="Projects/w/WIP/a.png"):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"picture")
        return path

    def test_an_agent_adds_arranges_and_comments_in_one_undoable_step(self):
        self.save(0, [node("robin", text="Mine")])
        out = self.edit({"op": "set", "id": "robin", "x": 400, "y": 10},
                        {"op": "add", "kind": "note", "id": "t", "text": "Try it", "near": "robin"},
                        {"op": "add", "kind": "callout", "on": "robin", "u": .2, "v": .8, "text": "Why?"},
                        {"op": "connect", "from": "t", "to": "robin"})
        self.assertEqual(out["revision"], 2)
        nodes = self.board()
        self.assertEqual((nodes["robin"]["x"], nodes["robin"]["text"], nodes["robin"].get("by")), (400, "Mine", None))
        added = nodes[out["ids"]["t"]]
        self.assertEqual(added["by"], "a")
        self.assertTrue(added["x"] >= 400 + 230)
        self.assertEqual(sorted(n["kind"] for n in nodes.values()), ["arrow", "callout", "note", "note"])
        last = spatial.owner_read(self.s, "w")["history"][0]
        self.assertEqual((last["by"], last["note"], len(last["ids"])), ("a", "Arranged it", 4))
        view = spatial.owner_write(self.s, {"world": "w", "undo": 2})
        self.assertEqual(view["nodes"], [node("robin", text="Mine")])
        self.assertTrue(view["history"][1]["undone"])
        with self.assertRaises(studio.ToolError):
            spatial.owner_write(self.s, {"world": "w", "undo": 2})
        with self.assertRaises(studio.ToolError):
            spatial.owner_write(self.s, {"world": "w", "undo": 1})

    def test_robins_words_are_never_rewritten_or_removed(self):
        self.save(0, [node("robin", text="Mine"), node("pen", "stroke", points=[[0, 0], [1, 1]])])
        for op in ({"op": "set", "id": "robin", "text": "Yours"}, {"op": "remove", "id": "robin"},
                   {"op": "set", "id": "robin", "color": "#ffffff"}, {"op": "set", "id": "pen", "x": 4}):
            with self.assertRaises(studio.ToolError):
                self.edit(op)
        key = self.edit({"op": "add", "kind": "note", "id": "t", "text": "Draft"})["ids"]["t"]
        self.edit({"op": "set", "id": key, "text": "Draft 2"})
        with self.assertRaises(studio.ToolError):
            self.s.register("c", name="C", role="worker", world="w", provider="fake")
            self.edit({"op": "remove", "id": key}, caller="c")
        nodes = spatial.owner_read(self.s, "w")["nodes"]
        nodes[-1] = {**nodes[-1], "text": "Robin's version"}
        self.assertTrue(self.save(3, nodes)["nodes"][-1]["edited"])
        with self.assertRaises(studio.ToolError):
            self.edit({"op": "set", "id": key, "text": "Back"})
        kept = spatial.owner_write(self.s, {"world": "w", "undo": 2})
        self.assertEqual(self.board()[key]["text"], "Robin's version")
        self.assertEqual(kept["revision"], 4)

    def test_both_write_at_once_and_nothing_is_lost(self):
        self.save(0, [node("one", text="1"), node("two", text="2"), node("three", text="3")])
        mine = [node("two", text="2 by Robin"), node("one", text="1"), node("new", text="from Robin")]
        self.edit({"op": "set", "id": "two", "x": 900}, {"op": "add", "kind": "note", "id": "t", "text": "from A"})
        nodes = {n["id"]: n for n in self.save(1, mine)["nodes"]}
        self.assertEqual((nodes["two"]["x"], nodes["two"]["text"]), (900, "2 by Robin"))
        self.assertNotIn("three", nodes)
        self.assertIn("new", nodes)
        self.assertEqual(sum(n.get("by") == "a" for n in nodes.values()), 1)
        with self.assertRaises(studio.Conflict):
            self.save(1, mine)

    def test_limits_switch_and_scope(self):
        with self.assertRaises(studio.ToolError):
            self.edit({"op": "add", "kind": "file", "path": self.picture("Projects/q/x.png")})
        with self.assertRaises(studio.ToolError):
            self.edit({"op": "add", "kind": "chat", "text": "x"})
        self.assertEqual(spatial.owner_read(self.s, "w")["revision"], 0)
        for i in range(spatial.EDITS):
            self.edit({"op": "add", "kind": "note", "text": str(i)})
        with self.assertRaises(studio.ToolError):
            self.edit({"op": "add", "kind": "note", "text": "more"})
        self.s.register("c", name="C", role="worker", world="w", provider="fake")
        spatial.owner_write(self.s, {"world": "w", "agents": False})
        with self.assertRaises(studio.ToolError):
            self.edit({"op": "add", "kind": "note", "text": "no"}, caller="c")
        self.assertFalse(self.call("read_space", "c")["may_edit"])

    def test_a_panel_is_checked_and_its_values_come_back(self):
        path = self.picture()
        controls = [{"type": "slider", "label": "Warmth", "prop": "warmth", "min": -9, "max": .6, "value": .2},
                    {"type": "choice", "label": "Look", "options": [{"label": "Dawn", "set": {"warmth": 5}}, {"label": "Night"}]},
                    {"type": "toggle", "label": "Black and white", "set": {"saturation": 0}}]
        out = self.edit({"op": "add", "kind": "file", "path": path, "id": "pic"},
                        {"op": "add", "kind": "panel", "id": "p", "title": "Light", "targets": ["pic"], "controls": controls})
        panel = self.board()[out["ids"]["p"]]
        self.assertEqual(panel["targets"], [out["ids"]["pic"]])
        self.assertEqual(panel["controls"][0]["min"], -1)
        self.assertEqual(panel["controls"][1]["options"][0]["set"], {"warmth": 1})
        self.assertEqual(panel["values"], {"c1": .2, "c2": None, "c3": False})
        self.assertEqual(self.board()[out["ids"]["pic"]]["look"], {"warmth": .2})
        for bad in ({"type": "html", "label": "x"}, {"type": "slider", "label": "x", "prop": "onclick"},
                    {"type": "choice", "label": "x", "options": [{"label": "a", "set": {"script": 1}}, {"label": "b"}]},
                    {"type": "slider", "label": "x", "min": 4, "max": 2}):
            with self.assertRaises(studio.ToolError):
                self.edit({"op": "add", "kind": "panel", "title": "x", "controls": [bad]})
        with self.assertRaises(studio.ToolError):
            self.edit({"op": "add", "kind": "panel", "title": "x", "targets": ["gone"], "controls": controls})
        nodes = spatial.owner_read(self.s, "w")["nodes"]
        nodes[1]["values"]["c1"] = .5
        self.save(1, nodes)
        seen = self.call("read_space")
        self.assertEqual(seen["nodes"][1]["values"]["c1"], .5)
        self.assertTrue(seen["nodes"][1]["yours"])

    def test_the_outline_tells_who_said_what_about_what(self):
        path = self.picture()
        self.save(0, [node("f", "file", path=path), node("n", text="Loose"),
                      node("c", "callout", text="Too dark", anchor={"id": "f", "u": .5, "v": .5}),
                      node("r", "arrow", **{"from": {"id": "f"}, "to": {"id": "n"}})])
        spatial.owner_write(self.s, {"world": "w", "asking": ["f", "gone"]})
        out = self.call("read_space")
        self.assertEqual(out["outline"]["about"][0], {"id": "f", "kind": "file", "what": path, "path": path,
                                                      "callouts": ["Too dark"], "leads_to": ["Loose"]})
        self.assertEqual(out["robin_asked_about"], ["f"])
        self.assertEqual(out["recent_edits"][0]["by"], "Robin")
        self.assertTrue(spatial.owner_read(self.s, "w", 1)["unchanged"])

    def test_collect_copies_into_the_seats_corner_only(self):
        path = self.picture()
        self.s.update("a", grant=["Projects/w/WIP"])
        first = self.call("collect", path=path, why="The light")["path"]
        self.assertEqual(first, "Projects/w/WIP/Explore/A/a.png")
        self.assertEqual(self.call("collect", path=path)["path"], "Projects/w/WIP/Explore/A/a-2.png")
        self.assertEqual((self.root / first).read_bytes(), b"picture")
        for other in (self.picture("Projects/q/x.png"), self.picture("Me/secret.png"), "Projects/w/WIP", "../x.png"):
            with self.assertRaises(studio.ToolError):
                self.call("collect", path=other)
        outside = self.root / "elsewhere"
        outside.mkdir()
        self.s.register("c", name="C", role="worker", world="w", provider="fake")
        (self.root / "Projects/w/Explore").symlink_to(outside)
        with self.assertRaises(studio.ToolError):
            self.call("collect", "c", path=path)
        self.assertEqual(list(outside.iterdir()), [])

    def test_discoveries_name_their_sources_and_lineage(self):
        path = self.picture()
        base = {"title": "T", "text": "Why", "nodes": [node("x", "file", path=path),
                node("y", "panel", title="Light", targets=["x"], controls=[{"type": "toggle", "label": "Mute", "set": {"saturation": 0}}])]}
        one = self.call("propose_space", **base, sources=[path])["id"]
        two = self.call("propose_space", **base, **{"from": one})["id"]
        with self.assertRaises(studio.ToolError):
            self.call("propose_space", **base, sources=["Me/secret.md"])
        with self.assertRaises(studio.ToolError):
            self.call("propose_space", **base, **{"from": "experiment_0"})
        found = {e["id"]: e for e in spatial.owner_read(self.s, "w")["experiments"]}
        self.assertEqual((found[one]["sources"], found[two]["from"]), ([path], one))
        self.assertEqual(found[one]["nodes"][1]["controls"][0]["targets"], [found[one]["nodes"][0]["id"]])
        spatial.owner_write(self.s, {"world": "w", "experiment": one, "status": "dismissed", "reason": "Too literal"})
        self.assertEqual({e["id"]: e for e in spatial.owner_read(self.s, "w")["experiments"]}[one]["reason"], "Too literal")


# -- over HTTP -------------------------------------------------------------------------------------

class SpatialHttpTests(TestCase):
    def test_owner_and_mcp_routes(self):
        fixture = fixtures.RobinApiTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        owner = fixture.host.owner_token
        token = fixture.tokens.issue(fixtures.WORKER)
        path = "/api/owner/space"
        query = path + "?world=w"
        self.assertEqual(fixture._get_json(query, token)[0], 401)
        self.assertEqual(fixture._post_json(path, {}, token)[0], 401)
        self.assertEqual(fixture._get_json(query, owner)[2]["revision"], 0)
        nodes = [node(text="a" * 80000)]
        data = {"world": "w", "revision": 0, "nodes": nodes}
        self.assertEqual(fixture.robin(path, data)[2]["nodes"], nodes)
        self.assertEqual(fixture.robin(path, data)[0], 409)
        self.assertEqual(fixture._get_json(query, owner)[2]["revision"], 1)
        self.assertEqual(fixture._get_json(path + "?world=none", owner)[0], 400)
        msg = {"method": "tools/list", "id": 1}
        exposed = {item["name"] for item in takama_mcp.handle(msg)["result"]["tools"]}
        self.assertTrue(set(takama_mcp.SPATIAL_TOOLS) <= exposed)
        out = fixture._post_json("/api/tool/read_space", {}, token)[2]["result"]
        self.assertTrue(out["nodes"][0]["truncated"])
        out = fixture._post_json("/api/tool/evolve_identity", {"form": "orbit"}, token)[2]["result"]
        self.assertEqual(out["agent"], fixtures.WORKER)


# -- several canvases ------------------------------------------------------------------------------

class BoardsTests(TestCase):
    """Several canvases in a project, and a conversation's own stage."""
    setUp, open_store, save, call = SpaceTests.setUp, SpaceTests.open_store, SpaceTests.save, SpaceTests.call

    def stage(self, agent="a"):
        return self.s.direct_room(agent)

    def test_canvases_are_separate_and_closing_keeps_them(self):
        self.save(0, [node(text="first")])
        made = spatial.owner_write(self.s, {"world": "w", "canvas": {"name": "Posters"}})
        self.assertEqual((made["board"], made["nodes"], [c["name"] for c in made["canvases"]]), ("w/c2", [], ["Canvas", "Posters"]))
        saved = spatial.owner_write(self.s, {"world": "w", "board": "w/c2", "revision": 0, "nodes": [node(text="second")]})
        self.assertEqual(saved["revision"], 1)
        self.assertEqual(spatial.owner_read(self.s, "w")["nodes"][0]["text"], "first")
        self.assertEqual(self.call("read_space", board="w/c2")["nodes"][0]["text"], "second")
        self.assertEqual([c["id"] for c in self.call("read_space")["canvases"]], ["w", "w/c2"])
        edit = self.call("edit_space", board="w/c2", note="Add", ops=[{"op": "add", "kind": "note", "text": "mine"}])
        self.assertEqual(edit["revision"], 2)
        undone = spatial.owner_write(self.s, {"world": "w", "board": "w/c2", "undo": 2})
        self.assertEqual((undone["board"], len(undone["nodes"])), ("w/c2", 1))
        spatial.owner_write(self.s, {"world": "w", "canvas": {"id": "w/c2", "closed": True}})
        with self.assertRaises(studio.ToolError):
            self.call("read_space", board="w/c2")
        again = spatial.owner_write(self.s, {"world": "w", "canvas": {"id": "w/c2", "closed": False, "name": "Prints"}})
        self.assertEqual(len(again["nodes"]), 1)
        for bad in ({"canvas": {"id": "w", "closed": True}}, {"canvas": {"name": " "}}, {"canvas": {"id": "q", "name": "x"}},
                    {"board": "w/c9", "revision": 0, "nodes": []}, {"board": "q", "revision": 0, "nodes": []}):
            with self.assertRaises(studio.ToolError):
                spatial.owner_write(self.s, {"world": "w", **bad})

    def test_main_can_work_in_a_joined_room_and_revise_without_touching_desk(self):
        room = self.s.open_room("w", "Story", ["a", "m"])["id"]
        edit = self.call("edit_space", "m", room=room, note="Map", ops=[
            {"op": "add", "kind": "note", "id": "beat", "text": "First"}])
        self.assertEqual(edit["board"], "w")
        self.call("edit_space", "m", room=room, note="Revision", ops=[
            {"op": "set", "id": edit["ids"]["beat"], "text": "Revised"}])
        self.assertEqual(self.call("read_space", "m", room=room)["nodes"][0]["text"], "Revised")
        self.assertEqual(self.call("read_space", "m")["nodes"], [])
        self.assertEqual(self.call("read_space", "m", board=room)["board"], "w")
        spatial.owner_write(self.s, {"world": "w", "agents": False})
        with self.assertRaises(studio.ToolError):
            self.call("edit_space", "m", room=room, note="No", ops=[{"op": "remove", "id": edit["ids"]["beat"]}])
        self.assertFalse(self.call("read_space", "m", board=room)["may_edit"])
        for caller, where in [("b", room), ("m", self.stage()), ("m", "missing")]:
            with self.assertRaises(studio.ToolError):
                self.call("read_space", caller, room=where)

    def test_preview_scopes_folder_and_returns_image_not_base64_in_text(self):
        folder = self.root / "Projects/w"
        for n in range(13):
            (folder / f"{n:02}.jpg").touch()
        (folder / ".hidden.jpg").touch()
        (self.root / "Projects/q/out.jpg").touch()
        (folder / "alias.jpg").symlink_to(self.root / "Projects/q/out.jpg")
        with mock.patch("work.media_preview.contact_sheet", return_value=(b"jpeg", "list")) as sheet:
            data = self.call("preview_media", folder="Projects/w")
            self.assertEqual(data["next"], 12)
            self.assertEqual(data["paths"], [f"Projects/w/{n:02}.jpg" for n in range(12)])
            for args in ({"paths": ["Projects/w/alias.jpg"]}, {"folder": "Projects/q"},
                         {"paths": ["Projects/q/out.jpg"]}, {"paths": ["Projects/w/.hidden.jpg"]}):
                with self.assertRaises(studio.ToolError):
                    self.call("preview_media", **args)
            sheet.assert_called_once()
        with mock.patch("work.media_preview.image_preview", return_value=(b"jpeg", "last")):
            tail = self.call("preview_media", folder="Projects/w", offset=12)
            self.assertEqual(tail["paths"], ["Projects/w/12.jpg"])
            self.assertIsNone(tail["next"])
        response = takama_mcp.handle({"id": 1, "method": "tools/call", "params": {"name": "preview_media"}},
                                     lambda *_: {"result": data})
        words, image = response["result"]["content"]
        self.assertNotIn(data["jpeg"], words["text"])
        self.assertEqual(image, {"type": "image", "mimeType": "image/jpeg", "data": data["jpeg"]})

    def test_what_is_shown_in_a_chat_with_one_agent_goes_to_the_projects_canvas(self):
        self.s.register("c", name="C", role="worker", world="w", provider="fake", parent="a")
        room = self.stage()
        done = self.call("edit_space", board=room, note="Show it", ops=[{"op": "add", "kind": "note", "text": "here"}])
        self.assertEqual((done["board"], done["revision"]), ("w", 1))
        self.assertNotIn("stage_of", self.call("read_space", board=room))
        self.assertEqual([n["text"] for n in spatial.owner_read(self.s, "w")["nodes"]], ["here"])
        self.assertEqual(spatial.owner_read(self.s, "w", board=room)["nodes"], [])
        spatial.owner_write(self.s, {"world": "w", "agents": False})
        with self.assertRaises(studio.ToolError):
            self.call("edit_space", board=room, note="No", ops=[{"op": "add", "kind": "note", "text": "x"}])
        for who in ("c", "b", "m"):
            with self.assertRaises(studio.ToolError):
                self.call("read_space", who, board=room)

    def test_what_is_shown_in_the_projects_conversation_goes_to_its_first_canvas(self):
        room = self.s.project_room("w")
        old = "w/" + room
        spatial.owner_write(self.s, {"world": "w", "board": room, "revision": 0, "nodes": [node(text="shown before")]})
        first = spatial.owner_read(self.s, "w")
        self.assertEqual([(c["id"], c["name"]) for c in first["canvases"]], [("w", "Canvas"), (old, "From the conversation")])
        self.assertEqual(first["nodes"], [])
        who = next(p for p in self.s.store.tables["threads"][room]["participants"] if p in ("a", "m"))
        spatial.owner_write(self.s, {"world": "w", "view": {"x": -700, "y": -400, "w": 1400, "h": 800}, "taken": []})
        done = self.call("edit_space", who, room=room, board=room, note="Show it", ops=[{"op": "add", "kind": "note", "text": "now"}])
        self.assertEqual(done["board"], "w")
        self.assertEqual([n["text"] for n in spatial.owner_read(self.s, "w")["nodes"]], ["now"])
        self.assertNotIn("stage_of", self.call("read_space", who, room=room, board=room))
        self.assertEqual([n["text"] for n in self.call("read_space", who, room=room, board=old)["nodes"]], ["shown before"])
        spatial.owner_write(self.s, {"world": "w", "agents": False})
        for board in (room, old):
            with self.assertRaises(studio.ToolError):
                self.call("edit_space", who, room=room, board=board, note="No", ops=[{"op": "add", "kind": "note", "text": "x"}])
        spatial.owner_write(self.s, {"world": "w", "canvas": {"id": old, "name": "Early ideas"}})
        shut = spatial.owner_write(self.s, {"world": "w", "canvas": {"id": old, "closed": True}})
        self.assertEqual([(c["name"], c.get("closed", False)) for c in shut["canvases"]], [("Canvas", False), ("Early ideas", True)])
        self.assertEqual([n["text"] for n in spatial.owner_read(self.s, "w", board=old)["nodes"]], ["shown before"])

    def test_an_older_stage_joins_the_projects_canvas_when_the_host_starts(self):
        self.s.register("p", name="P", role="pm", world="q", provider="fake")
        room, other = self.s.project_room("w"), self.s.project_room("q")
        old, named = "w/" + room, "q/" + other
        self.save(0, [node("first", x=100, y=40, w=200, h=100)])
        spatial.owner_write(self.s, {"world": "w", "board": room, "revision": 0, "nodes": [
            node("a", x=-900, y=500, w=100, h=80), node("b", "arrow", x=-700, y=640, w=60, h=40, **{"from": {"id": "a", "u": 1, "v": 1}})]})
        spatial.owner_write(self.s, {"world": "q", "board": other, "revision": 0, "nodes": [node("kept")]})
        spatial.owner_write(self.s, {"world": "q", "canvas": {"id": named, "name": "Early ideas"}})
        self.s.set_desk(self.s.book.open("desk", self.root / "Operations", "Desk", ["m", studio.ROBIN])["id"])
        direct, desk = "w/" + self.stage(), "desk/" + self.s.desk_thread()
        spatial.owner_write(self.s, {"world": "w", "board": direct, "revision": 0, "nodes": [node("d", x=0, y=0, w=100, h=80)]})
        spatial.owner_write(self.s, {"world": "desk", "board": desk, "revision": 0, "nodes": [node("m", x=5, y=6)]})
        self.assertEqual(spatial.gather_stages(self.store), [old, direct, desk])
        first = spatial.owner_read(self.s, "w")
        self.assertEqual([c["name"] for c in first["canvases"]], ["Canvas"])
        self.assertEqual([(n["id"], n["x"], n["y"]) for n in first["nodes"]],
                         [("first", 100, 40), ("a", 460, 40), ("b", 660, 180), ("d", 880, 40)])
        self.assertEqual([(n["id"], n["x"], n["y"]) for n in spatial.owner_read(self.s, "desk")["nodes"]], [("m", 5, 6)])
        self.assertEqual(first["nodes"][2]["from"], {"id": "a", "u": 1, "v": 1})
        self.assertEqual(spatial.owner_read(self.s, "w", board=old)["nodes"], [])
        self.assertEqual([c["name"] for c in spatial.owner_read(self.s, "q")["canvases"]], ["Canvas", "Early ideas"])
        self.assertEqual(spatial.owner_read(self.s, "w", board=direct)["nodes"], [])
        # its history still holds what it showed
        back = spatial.owner_write(self.s, {"world": "w", "board": old, "revision": 2, "restore": 1})
        self.assertEqual([n["id"] for n in back["nodes"]], ["a", "b"])
        self.assertEqual(spatial.gather_stages(self.store), [], "an id already on the canvas stays where it is")
        spatial.owner_write(self.s, {"world": "w", "board": old, "revision": 3, "nodes": []})
        self.assertEqual(spatial.gather_stages(self.store), [])

    def test_work_lands_in_view_and_off_the_chat(self):
        room = self.stage()
        chat = {"x": -260, "y": -300, "w": 520, "h": 600}
        spatial.owner_write(self.s, {"world": "w", "view": {"x": -700, "y": -400, "w": 1400, "h": 800}, "taken": [chat]})
        self.assertEqual(self.call("read_space", board=room)["on_robins_screen"]["taken"], [chat])
        for i in range(3):
            self.call("edit_space", board=room, note="Show", ops=[{"op": "add", "kind": "note", "text": str(i)}])
        nodes = spatial.owner_read(self.s, "w")["nodes"]
        for n in nodes:
            self.assertTrue(-700 <= n["x"] and n["x"] + n["w"] <= 700 and -400 <= n["y"] and n["y"] + n["h"] <= 400)
        boxes = nodes + [chat]
        for i, a in enumerate(boxes):
            for b in boxes[i + 1:]:
                self.assertFalse(a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"])
        with self.assertRaises(studio.ToolError):
            spatial.owner_write(self.s, {"world": "w", "board": room, "view": {"x": 1, "y": 1, "w": 1}, "taken": []})

    def test_drawings_are_checked_data(self):
        (self.root / "Projects/w/ok.png").write_bytes(b"x")
        good = [{"kind": "diagram", "items": ["a", {"title": "b", "line": "by dawn", "kind": "choice"}, {"title": "c"}],
                 "links": [{"from": 0, "to": 2, "text": "then"}]},
                {"kind": "slides", "slides": [{"title": "One", "path": "Projects/w/ok.png"}, {"text": "Two"}]},
                {"kind": "chart", "chart": {"type": "bars", "labels": ["x", "y"], "series": [{"name": "n", "values": [1, 2.5]}]}},
                {"kind": "scene", "scene": {"objects": [{"shape": "box", "at": [0, 900, 0], "color": "#aabbcc"}]}}]
        self.call("edit_space", note="Draw", ops=[{"op": "add", **n} for n in good])
        nodes = self.call("read_space")["nodes"]
        self.assertEqual([n["kind"] for n in nodes], ["diagram", "slides", "chart", "scene"])
        self.assertEqual(nodes[3]["scene"]["objects"][0], {"shape": "box", "at": [0, 50.0, 0], "size": [1, 1, 1], "color": "#aabbcc"})
        for bad in ({"kind": "diagram", "items": ["a", "b"], "links": [{"from": 0, "to": 5}]},
                    {"kind": "diagram", "items": ["a", {"title": "b", "kind": "sparkly"}]},
                    {"kind": "diagram", "items": ["a", {"kind": "start"}]}, {"kind": "compare", "items": ["a", {"title": "b"}]},
                    {"kind": "note", "text": "x", "slides": [{"title": "One"}]}, {"kind": "slides"},
                    {"kind": "slides", "slides": [{"path": "Me/secret.md"}]},
                    {"kind": "chart", "chart": {"type": "bars", "labels": ["x"], "series": [{"values": [1, 2]}]}},
                    {"kind": "scene", "scene": {"objects": [{"shape": "box", "script": "x"}]}},
                    {"kind": "scene", "scene": {"objects": [{"shape": "box", "at": [1, 2]}]}}):
            with self.assertRaises(studio.ToolError, msg=str(bad)):
                self.call("edit_space", note="Draw", ops=[{"op": "add", **bad}])
