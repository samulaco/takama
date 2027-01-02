"""Dated boards on a canvas: where a new one goes, how it fills and grows, and what a reader gets of the older ones."""
from unittest import TestCase

from studio import studio
from tables import dated_boards
from tables import spatial
import test_spatial


class DatedBoardTests(TestCase):
    setUp, open_store, save, call = test_spatial.SpaceTests.setUp, test_spatial.SpaceTests.open_store, test_spatial.SpaceTests.save, test_spatial.SpaceTests.call

    def edit(self, *ops, caller="a", **args):
        return self.call("edit_space", caller, note="Work", ops=list(ops), **args)["ids"]

    def board(self, key=None):
        return {n["id"]: n for n in spatial.owner_read(self.s, "w", board=key)["nodes"]}

    def test_a_board_is_dated_and_goes_right_of_everything(self):
        self.save(0, [test_spatial.node("old", x=100, y=50, w=300, h=200)])
        one = self.edit({"op": "add", "kind": "section", "id": "one", "title": "Rough cut A"})["one"]
        two = self.edit({"op": "add", "kind": "section", "id": "two", "title": "Rough cut B"})["two"]
        now = self.board()
        self.assertEqual((now[one]["x"], now[one]["y"]), (400 + dated_boards.GAP, 50))
        self.assertTrue(now[one]["at"])
        self.assertEqual((now[two]["x"], now[two]["y"]), (now[one]["x"] + now[one]["w"] + dated_boards.GAP, 50))

    def test_a_board_goes_past_what_is_in_the_way(self):
        self.save(0, [{"id": "s", "kind": "section", "title": "A", "x": 0, "y": 0, "w": 1000, "h": 600, "at": "2026-01-01"},
                      test_spatial.node("wall", x=1300, y=900, w=200, h=200)])
        new = self.edit({"op": "add", "kind": "section", "id": "b", "title": "B"})["b"]
        self.assertEqual(self.board()[new]["x"], 1500 + dated_boards.GAP)

    def test_it_fills_in_reading_order_and_grows(self):
        ids = self.edit({"op": "add", "kind": "section", "id": "s", "title": "Session"},
                        *({"op": "add", "kind": "note", "id": "n" + str(i), "text": str(i), "w": 480, "h": 300} for i in range(7)))
        now = self.board()
        s, things = now[ids["s"]], [now[ids["n" + str(i)]] for i in range(7)]
        self.assertEqual([(n["y"], n["x"]) for n in things], sorted((n["y"], n["x"]) for n in things))
        self.assertEqual(len({n["y"] for n in things}), 3)
        self.assertEqual(s["y"] + s["h"], things[-1]["y"] + 300 + dated_boards.PAD)
        self.assertEqual(len(dated_boards.inside(s, list(now.values()))), 7)
        # the next call goes on where the last one stopped
        more = self.edit({"op": "add", "kind": "note", "id": "m", "text": "more", "w": 480, "h": 100})["m"]
        self.assertEqual(self.board()[more]["y"], things[-1]["y"])

    def test_in_and_near_choose_an_older_board_and_a_wide_thing_widens_the_last(self):
        ids = self.edit({"op": "add", "kind": "section", "id": "a", "title": "A"}, {"op": "add", "kind": "section", "id": "b", "title": "B"},
                        {"op": "add", "kind": "note", "id": "new", "text": "new"},
                        {"op": "add", "kind": "note", "id": "old", "text": "old", "in": "a"},
                        {"op": "add", "kind": "note", "id": "by", "text": "beside", "near": "old"},
                        {"op": "add", "kind": "diagram", "id": "wide", "items": ["x", "y"], "w": 2400, "h": 300})
        now = list(self.board().values())
        held = {k: {n["id"] for n in dated_boards.inside(self.board()[ids[k]], now)} for k in "ab"}
        self.assertEqual(held, {"a": {ids["old"], ids["by"]}, "b": {ids["new"], ids["wide"]}})

    def test_moving_a_board_brings_what_is_in_it(self):
        ids = self.edit({"op": "add", "kind": "section", "id": "s", "title": "S"}, {"op": "add", "kind": "note", "id": "n", "text": "n"})
        was = self.board()
        self.edit({"op": "set", "id": ids["s"], "x": was[ids["s"]]["x"] + 500, "title": "Renamed"})
        now = self.board()
        self.assertEqual(now[ids["n"]]["x"] - was[ids["n"]]["x"], 500)
        self.assertEqual(now[ids["s"]]["title"], "Renamed")
        self.edit({"op": "remove", "id": ids["s"]})
        self.assertEqual(set(self.board()), {ids["n"]})

    def test_what_a_board_refuses(self):
        s = self.edit({"op": "add", "kind": "section", "id": "s", "title": "S"})["s"]
        self.save(1, [*self.board().values(), test_spatial.node("mine"), {"id": "his", "kind": "section", "title": "His", "x": 0, "y": 5000, "w": 900, "h": 500}])
        for bad in ({"op": "add", "kind": "section"}, {"op": "add", "kind": "section", "title": " "},
                    {"op": "add", "kind": "section", "title": "x", "text": "y"}, {"op": "add", "kind": "section", "title": "x", "in": s},
                    {"op": "add", "kind": "section", "title": "x", "w": "wide"}, {"op": "add", "kind": "note", "text": "x", "in": "mine"},
                    {"op": "add", "kind": "note", "text": "x", "in": "gone"}, {"op": "set", "id": s, "x": "left"},
                    {"op": "set", "id": s, "text": "x"}, {"op": "set", "id": "his", "title": "Mine now"}, {"op": "remove", "id": "his"}):
            with self.assertRaises(studio.ToolError, msg=str(bad)):
                self.edit(bad)

    def test_a_reader_gets_the_newest_board_and_a_line_for_the_older_ones(self):
        ids = self.edit({"op": "add", "kind": "section", "id": "a", "title": "A"}, {"op": "add", "kind": "note", "id": "first", "text": "first"},
                        {"op": "add", "kind": "note", "id": "asked", "text": "asked"},
                        {"op": "add", "kind": "callout", "on": "first", "text": "hm", "id": "c"},
                        {"op": "add", "kind": "section", "id": "b", "title": "B"}, {"op": "add", "kind": "note", "id": "second", "text": "second"})
        spatial.owner_write(self.s, {"world": "w", "asking": [ids["asked"]]})
        out = self.call("read_space")
        self.assertEqual([(s["title"], s["things"]) for s in out["sections"]][0], ("B", 1))
        self.assertEqual(out["sections"][1]["id"], ids["a"])
        got = {n["id"] for n in out["nodes"]}
        self.assertTrue({ids["a"], ids["b"], ids["second"], ids["asked"]} <= got)
        self.assertNotIn(ids["first"], got)
        self.assertEqual(out["robin_asked_about"], [ids["asked"]])
        one = {n["id"] for n in self.call("read_space", **{"in": ids["a"]})["nodes"]}
        self.assertEqual(one, {ids["a"], ids["first"], ids["asked"], ids["c"]})
        with self.assertRaises(studio.ToolError):
            self.call("read_space", **{"in": "gone"})

    def test_canvases_say_which_one_robin_has_open_and_when_each_changed(self):
        film = spatial.owner_write(self.s, {"world": "w", "canvas": {"name": "Film"}})["board"]
        spatial.owner_write(self.s, {"world": "w", "view": {"x": 0, "y": 0, "w": 900, "h": 600}, "taken": []})
        spatial.owner_write(self.s, {"world": "w", "board": film, "view": {"x": 0, "y": 0, "w": 900, "h": 600}, "taken": []})
        self.edit({"op": "add", "kind": "note", "text": "x"}, board=film)
        self.assertEqual(self.call("read_space")["canvases"],
                         [{"id": "w", "name": "Canvas"}, {"id": film, "name": "Film", "robin_has_it_open": True}])
        still = spatial.owner_read(self.s, "w", since=0)
        self.assertTrue(still["unchanged"])
        self.assertEqual([(c["id"], c["revision"]) for c in still["canvases"]], [("w", 0), (film, 1)])
