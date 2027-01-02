"""Worlds and files Main and the owner organise: opening, nesting, closing, moving and copying."""
import os
import tempfile
import unittest
from pathlib import Path

from studio import studio as studio_mod
from host_case import HostCase
from work import worlds
from agents import read_scope


def note(folder, text="# x\n"):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (folder.name + ".md")).write_text(text)


class Fixture(HostCase):
    def setUp(self):
        super().setUp()
        self.trash = tempfile.TemporaryDirectory()
        worlds.TRASH_ROOT = self.trash.name
        self.tidewater = self.vault / "Projects" / "Tidewater"
        note(self.tidewater)
        note(self.tidewater / "It's Late")
        note(self.tidewater / "The Far Shore")
        (self.tidewater / "The Far Shore" / "WIP").mkdir()
        (self.tidewater / "The Far Shore" / "WIP" / "cut-3.mp4").write_text("v")

    def tearDown(self):
        worlds.TRASH_ROOT = None
        self.trash.cleanup()
        super().tearDown()

    def main(self, tool, **args):
        return self.host.call_tool("agt_main", tool, args)

    def world(self, world_id):
        return self.store.tables["worlds"][world_id]


# -- opening projects ------------------------------------------------------------------------------

class OpeningOngoingProjects(Fixture):
    def test_category_projects_open_with_only_real_project_parents(self):
        category = self.vault / "Projects" / "Computational Explorations"
        grasshopper = category / "Grasshopper"
        note(grasshopper)
        note(grasshopper / "Bramble")
        listing = {p["folder"]: p for p in self.main("projects")["projects"]}
        category_key = "Projects/Computational Explorations"
        project_key = category_key + "/Grasshopper"
        subproject_key = project_key + "/Bramble"

        self.assertNotIn(category_key, listing)
        self.assertNotIn("parent", listing[project_key])
        self.assertEqual(listing[subproject_key]["parent"], project_key)
        opened = self.main("open_project", folder=subproject_key)
        self.assertEqual(self.world(opened["inside"])["name"], "Grasshopper")
        self.assertEqual(self.main("open_project", folder=subproject_key)["world"], opened["world"])

    def test_categories_do_not_follow_symlinks_or_scan_bookkeeping(self):
        category = self.vault / "Projects" / "Category"
        category.mkdir()
        (category / "Alias").symlink_to(self.tidewater, target_is_directory=True)
        note(category / ".Hidden")
        note(category / "TAKAMA")
        (category / "Linked Note").mkdir()
        (category / "Linked Note" / "Linked Note.md").symlink_to(self.tidewater / "Tidewater.md")

        folders = [p["folder"] for p in self.main("projects")["projects"]]
        self.assertFalse(any(folder.startswith("Projects/Category/") for folder in folders))

    def test_sub_projects_are_listed_under_their_project(self):
        listing = {p["folder"]: p for p in self.main("projects")["projects"]}
        self.assertEqual(listing["Projects/Tidewater/It's Late"]["parent"], "Projects/Tidewater")
        self.assertNotIn("parent", listing["Projects/Tidewater"])

    def test_a_sub_project_opens_nested_and_its_parent_opens_too(self):
        result = self.main("open_project", folder="Projects/Tidewater/It's Late")
        self.assertTrue(result["opened"])
        parent = result["inside"]
        self.assertEqual(self.world(parent)["name"], "Tidewater")
        self.assertEqual(self.world(result["world"])["parent"], parent)
        self.assertIsNotNone(self.studio.project_room(result["world"]))

    def test_opening_it_again_gives_the_same_world_never_a_copy(self):
        first = self.main("open_project", folder="Projects/Tidewater/It's Late")
        again = self.main("open_project", folder="Projects/Tidewater/It's Late/It's Late.md")
        self.assertEqual(again["world"], first["world"])
        self.assertFalse(again["opened"])
        self.assertEqual(sum(1 for w in self.store.tables["worlds"].values() if w.get("name") == "It's Late"), 1)

    def test_a_new_project_with_the_name_of_an_existing_one_is_refused(self):
        with self.assertRaises(studio_mod.ToolError) as ctx:
            self.main("propose_project", name="It's late", template="blank", provider="codex")
        self.assertIn("Projects/Tidewater/It's Late", str(ctx.exception))
        self.assertFalse((self.vault / "Projects" / "It's late").exists())

    def test_robin_opens_a_sub_project_from_the_desk_nested_too(self):
        view = self.host.robin_add_world({"folder": "Projects/Tidewater/The Far Shore"})
        self.assertEqual(view["parent"], self.world(view["id"])["parent"])
        self.assertEqual(self.world(view["parent"])["name"], "Tidewater")

    def test_main_never_opens_or_lists_a_private_folder(self):
        note(self.vault / "Inbox", "# inbox")
        (self.vault / "Inbox" / "Inbox.md").write_text("x")
        self.assertNotIn("Inbox", [p["folder"] for p in self.main("projects")["projects"]])
        with self.assertRaises(studio_mod.ToolError):
            self.main("open_project", folder="Inbox")
        self.assertEqual(self.host.robin_add_world({"folder": "Inbox"})["name"], "Inbox")

    def test_only_main_organises(self):
        self.studio.register("agt_pm", name="Portfolio PM", role="pm", world="portfolio", provider="codex", session="p")
        with self.assertRaises(studio_mod.ToolError):
            self.host.call_tool("agt_pm", "open_project", {"folder": "Projects/Tidewater"})


# -- editing and closing ---------------------------------------------------------------------------

class EditingWorlds(Fixture):
    def setUp(self):
        Fixture.setUp(self)
        self.its_late = self.main("open_project", folder="Projects/Tidewater/It's Late")["world"]
        self.parent = self.world(self.its_late)["parent"]

    def test_rename_recolour_and_a_new_planet(self):
        self.main("organize_world", world=self.its_late, name="It's Late (film)", color="pink", planet="planet-dune-v2")
        view = [w for w in self.host.robin_state()["worlds"] if w["id"] == self.its_late][0]
        self.assertEqual((view["name"], view["color"], view["planet"]), ("It's Late (film)", "pink", "planet-dune-v2"))

    def test_every_world_has_a_colour_before_anyone_picks_one(self):
        colours = {w["id"]: w["color"] for w in self.host.robin_state()["worlds"]}
        self.assertTrue(all(c in worlds.COLORS for c in colours.values()))

    def test_nesting_is_one_level_deep(self):
        with self.assertRaises(studio_mod.ToolError):
            self.main("organize_world", world=self.parent, parent=self.its_late)
        with self.assertRaises(studio_mod.ToolError):
            self.main("organize_world", world=self.its_late, parent=self.its_late)
        self.main("organize_world", world=self.its_late, parent=None)
        self.assertIsNone(self.world(self.its_late)["parent"])

    def test_bad_values_are_refused(self):
        for changes in ({"color": "plaid"}, {"planet": "planet-x"}, {"name": ""}, {"folder": "x"}):
            with self.assertRaises(studio_mod.ToolError):
                worlds.edit_world(self.studio, self.its_late, changes)

    def test_robin_edits_from_the_page(self):
        self.host.robin_studio("world_edit", {"world": self.its_late, "changes": {"color": "teal"}})
        self.assertEqual(self.world(self.its_late)["color"], "teal")


class ClosingWorlds(Fixture):
    def setUp(self):
        Fixture.setUp(self)
        self.its_late = self.main("open_project", folder="Projects/Tidewater/It's Late")["world"]
        self.studio.register("agt_late", name="It's Late PM", role="pm", world=self.its_late, provider="codex", session="s1")

    def answer(self, entry_id, option):
        self.studio.robin_decide(entry_id, option)

    def test_main_asks_on_a_card_and_nothing_closes_before_robin_answers(self):
        asked = self.main("close_world", world=self.its_late, reason="Opened by mistake.")
        entry = self.store.tables["thread_entries"][asked["asked"]]
        self.assertEqual(entry["options"], [worlds.CLOSE_IT, worlds.KEEP_IT])
        self.assertIn("It's Late PM", entry["text"])
        self.assertFalse(self.world(self.its_late).get("closed"))
        self.answer(asked["asked"], 1)
        self.assertFalse(self.world(self.its_late).get("closed"))

    def test_close_it_stops_and_retires_its_seats_and_keeps_the_folder(self):
        asked = self.main("close_world", world=self.its_late, reason="Opened by mistake.")
        self.answer(asked["asked"], 0)
        self.assertTrue(self.world(self.its_late).get("closed"))
        seat = self.studio.agent("agt_late")
        self.assertTrue(seat["retired"] and seat["stopped"])
        self.assertNotIn(self.its_late, [w["id"] for w in self.host.robin_state()["worlds"]])
        self.assertEqual([a["state"] for a in self.host.robin_state()["agents"] if a["id"] == "agt_late"], ["retired"])
        self.assertTrue((self.tidewater / "It's Late" / "It's Late.md").exists())

    def test_a_retired_seat_is_not_woken_by_messages(self):
        self.host.close_world(self.its_late)
        with self.assertRaises(studio_mod.ToolError):
            self.main("assign", worker="agt_late", brief="Carry on.")

    def test_opening_the_folder_again_reopens_the_world(self):
        self.host.close_world(self.its_late)
        again = self.main("open_project", folder="Projects/Tidewater/It's Late")
        self.assertEqual(again["world"], self.its_late)
        self.assertTrue(again["opened"])
        self.assertFalse(self.world(self.its_late).get("closed"))

    def test_closing_a_parent_brings_its_sub_worlds_to_the_top(self):
        parent = self.world(self.its_late)["parent"]
        self.host.robin_studio("world_close", {"world": parent})
        self.assertIsNone(self.world(self.its_late)["parent"])
        self.assertFalse(self.world(self.its_late).get("closed"))


# -- folders that are gone -------------------------------------------------------------------------

class FoldersThatAreGone(Fixture):
    def test_a_world_whose_folder_is_gone_closes_at_start_and_its_seats_retire(self):
        stray = self.vault / "Projects" / "It's late"
        note(stray)
        world = self.host.robin_add_world({"folder": "Projects/It's late"})["id"]
        self.studio.register("agt_lead", name="lead", role="pm", world=world, provider="codex", session="s")
        os.rename(stray, Path(self.trash.name) / "It's late")
        stopped = []
        self.assertEqual(worlds.close_orphans(self.studio, lambda seat: stopped.append(seat["id"])), [world])
        self.assertEqual(stopped, ["agt_lead"])
        self.assertTrue(self.world(world)["closed"])
        self.assertTrue(self.studio.agent("agt_lead")["retired"])
        self.assertFalse(stray.exists(), "nothing makes a new empty folder in its place")
        self.assertTrue(any("its folder is gone" in a["text"] for a in self.store.tables["activity"].values()))

    def test_a_missing_drive_closes_nothing(self):
        world = self.host.robin_add_world({"folder": "Projects/Tidewater"})["id"]
        self.store.commit({"worlds": {world: {**self.world(world), "folder": "/Volumes/Gone/Projects/Tidewater"}}})
        self.assertEqual(worlds.close_orphans(self.studio, lambda seat: None), [])
        self.assertFalse(self.world(world).get("closed"))

    def test_worlds_with_their_folders_stay_open(self):
        world = self.main("open_project", folder="Projects/Tidewater/It's Late")["world"]
        self.assertEqual(worlds.close_orphans(self.studio, lambda seat: None), [])
        self.assertFalse(self.world(world).get("closed"))


# -- files for the owner ---------------------------------------------------------------------------

class FilesForRobin(Fixture):
    def test_trash_goes_to_the_trash_and_undo_brings_it_back(self):
        stray = self.vault / "Projects" / "It's late"
        note(stray)
        result = self.main("trash_file", path="Projects/It's late")
        self.assertFalse(stray.exists())
        trashed = list(Path(self.trash.name).glob("TAKAMA */It's late"))
        self.assertEqual(len(trashed), 1)
        self.assertEqual(self.host.robin_state()["file_ops"][0]["from"], "Projects/It's late")
        self.host.robin_studio("file_undo", {"op": result["undo"]})
        self.assertTrue((stray / "It's late.md").exists())
        self.assertEqual(self.host.robin_state()["file_ops"], [])

    def test_move_and_undo(self):
        result = self.main("move_file", path="Projects/Tidewater/The Far Shore/WIP/cut-3.mp4",
                           to="Projects/Tidewater/The Far Shore/Final/cut-3.mp4")
        self.assertTrue((self.tidewater / "The Far Shore" / "Final" / "cut-3.mp4").exists())
        self.host.robin_studio("file_undo", {"op": result["undo"]})
        self.assertTrue((self.tidewater / "The Far Shore" / "WIP" / "cut-3.mp4").exists())

    def test_protected_private_and_hidden_paths_never_move(self):
        (self.vault / "Knowledge").mkdir()
        (self.vault / "Knowledge" / "fact.md").write_text("x")
        (self.vault / "Me").mkdir()
        (self.vault / "Me" / "Me.md").write_text("x")
        (self.vault / "AGENTS.md").write_text("x")
        for path in ("Knowledge/fact.md", "Me/Me.md", "AGENTS.md", ".obsidian", "../outside", "/etc/hosts"):
            with self.assertRaises(studio_mod.ToolError, msg=path):
                self.main("trash_file", path=path)
        with self.assertRaises(studio_mod.ToolError):
            self.main("move_file", path="Projects/Tidewater/The Far Shore/WIP/cut-3.mp4", to="Knowledge/cut-3.mp4")
        self.assertTrue((self.vault / "Knowledge" / "fact.md").exists())

    def test_an_open_worlds_folder_and_its_conversations_stay(self):
        world = self.main("open_project", folder="Projects/Tidewater/It's Late")["world"]
        self.studio.ensure_project_room(world)
        for path in ("Projects/Tidewater/It's Late", "Projects/Tidewater", "Projects/Tidewater/It's Late/TAKAMA"):
            with self.assertRaises(studio_mod.ToolError, msg=path):
                self.main("trash_file", path=path)

    def test_a_closed_worlds_folder_can_go_whole(self):
        stray = self.vault / "Projects" / "The far shore"
        note(stray)
        world = self.host.robin_add_world({"folder": "Projects/The far shore"})["id"]
        self.studio.ensure_project_room(world)
        (stray / "TAKAMA" / "threads").mkdir(parents=True, exist_ok=True)
        (stray / "TAKAMA" / "threads" / "room.md").write_text("x")
        self.host.close_world(world)
        self.main("trash_file", path="Projects/The far shore")
        self.assertFalse(stray.exists())

    def test_links_never_move_and_paths_through_them_neither(self):
        (self.vault / "Me").mkdir()
        (self.vault / "Me" / "Me.md").write_text("x")
        os.symlink(self.tidewater / "The Far Shore", self.tidewater / "shortcut")
        os.symlink(self.vault / "Me", self.tidewater / "me-link")
        for path in ("Projects/Tidewater/shortcut", "Projects/Tidewater/shortcut/WIP/cut-3.mp4", "Projects/Tidewater/me-link"):
            with self.assertRaises(studio_mod.ToolError, msg=path):
                self.main("trash_file", path=path)
        self.assertTrue((self.tidewater / "The Far Shore" / "WIP" / "cut-3.mp4").exists())

    def test_the_new_place_must_be_free(self):
        with self.assertRaises(studio_mod.ToolError):
            self.main("move_file", path="Projects/Tidewater/It's Late/It's Late.md",
                      to="Projects/Tidewater/Tidewater.md")


# -- sub-projects and status -----------------------------------------------------------------------

class WhoseFoldersAreWhose(Fixture):
    def test_a_sub_worlds_pm_and_its_parents_pm_each_hear_about_the_other(self):
        child = self.main("open_project", folder="Projects/Tidewater/It's Late")
        inside = worlds.nesting_note(self.studio, child["world"])
        self.assertIn("sub-project of Tidewater (Projects/Tidewater)", inside)
        around = worlds.nesting_note(self.studio, child["inside"])
        self.assertIn("It's Late (Projects/Tidewater/It's Late)", around)
        self.assertIn("Don't write in their folders", around)
        self.assertEqual(worlds.nesting_note(self.studio, "portfolio"), "")


class RealStatus(Fixture):
    def test_status_lists_the_note_handoffs_and_newest_files_with_dates(self):
        world = self.main("open_project", folder="Projects/Tidewater/The Far Shore")["world"]
        takama = self.tidewater / "The Far Shore" / "TAKAMA"
        (takama / "threads").mkdir(parents=True, exist_ok=True)
        (takama / "threads" / "secret.md").write_text("conversation")
        (takama / "handoff.md").write_text("cut 3")
        old = self.tidewater / "The Far Shore" / "The Far Shore.md"
        os.utime(old, (1_700_000_000, 1_700_000_000))
        status = self.main("project_status", project=world)
        self.assertEqual(status["note"]["path"], "Projects/Tidewater/The Far Shore/The Far Shore.md")
        self.assertTrue(status["note"]["modified"].startswith("2023"))
        self.assertEqual([h["path"] for h in status["handoffs"]], ["Projects/Tidewater/The Far Shore/TAKAMA/handoff.md"])
        paths = [n["path"] for n in status["newest"]]
        self.assertIn("Projects/Tidewater/The Far Shore/WIP/cut-3.mp4", paths)
        self.assertFalse(any("threads" in p for p in paths))
        self.assertLess(paths.index("Projects/Tidewater/The Far Shore/WIP/cut-3.mp4"),
                        paths.index("Projects/Tidewater/The Far Shore/The Far Shore.md"))


# -- boundaries ------------------------------------------------------------------------------------

class WorldBoundaries(Fixture):
    """Paths that try to cross a world's boundaries."""

    def test_a_move_never_follows_a_link_swapped_in_after_the_check(self):
        outside = Path(self.trash.name) / "outside"
        outside.mkdir()
        (self.tidewater / "box").mkdir()
        (self.tidewater / "box" / "a.txt").write_text("a")
        os.rename(self.tidewater / "box", self.tidewater / "box-real")
        os.symlink(outside, self.tidewater / "box")
        with self.assertRaises(studio_mod.ToolError):
            worlds._anchored_move(Path(os.path.realpath(self.vault)), ("Projects", "Tidewater", "box", "a.txt"),
                                  Path(os.path.realpath(self.vault)), ("Projects", "b.txt"))
        self.assertEqual(list(outside.iterdir()), [])

    def test_a_move_never_overwrites_what_appeared_meanwhile(self):
        root = Path(os.path.realpath(self.vault))
        (self.tidewater / "new.txt").write_text("Robin's")
        with self.assertRaises(FileExistsError):
            worlds._anchored_move(root, ("Projects", "Tidewater", "Tidewater.md"), root, ("Projects", "Tidewater", "new.txt"))
        self.assertEqual((self.tidewater / "new.txt").read_text(), "Robin's")

    def test_undo_checks_both_ends_again(self):
        stray = self.vault / "Projects" / "Stray"
        note(stray)
        op = self.main("trash_file", path="Projects/Stray")["undo"]
        outside = Path(self.trash.name) / "elsewhere"
        outside.mkdir()
        os.symlink(outside, self.vault / "Projects" / "Stray")
        with self.assertRaises((studio_mod.ToolError, studio_mod.Conflict)):
            self.host.robin_studio("file_undo", {"op": op})
        self.assertEqual(list(outside.iterdir()), [])

    def test_undo_never_moves_what_became_an_open_worlds_folder(self):
        note(self.vault / "Projects" / "Spare")
        op = self.main("move_file", path="Projects/Spare", to="Projects/Tidewater/Spare")["undo"]
        self.main("open_project", folder="Projects/Tidewater/Spare")
        with self.assertRaises(studio_mod.ToolError):
            self.host.robin_studio("file_undo", {"op": op})
        self.assertTrue((self.tidewater / "Spare" / "Spare.md").exists())

    def test_opening_refuses_a_projects_folder_reached_through_a_link(self):
        elsewhere = Path(self.trash.name) / "Elsewhere"
        note(elsewhere)
        os.symlink(elsewhere, self.vault / "Projects" / "Linked")
        with self.assertRaises(studio_mod.ToolError):
            worlds.open_project(self.studio, self.vault, "Projects/Linked", by="Robin")

    def test_a_parent_seat_never_reads_a_sub_worlds_conversations_or_held_takes(self):
        child = self.main("open_project", folder="Projects/Tidewater/It's Late")["world"]
        self.studio.ensure_project_room(child)
        (self.tidewater / "It's Late" / "TAKAMA" / "held").mkdir(parents=True, exist_ok=True)
        sight = read_scope.for_agent(self.vault, "pm", self.tidewater)
        private = [read_scope._fold(p) for p in sight.private]
        for meta in ("threads", "held"):
            self.assertIn(read_scope._fold(os.path.realpath(self.tidewater) + "/It's Late/TAKAMA/" + meta), private)

    def test_status_stays_in_projects_and_skips_meta_in_any_case(self):
        (self.vault / "Operations" / "Calendar.md").write_text("private")
        for bad in ("Operations", "Projects/Tidewater/The Far Shore/TAKAMA/held"):
            with self.assertRaises(studio_mod.ToolError, msg=bad):
                self.main("project_status", project=bad)
        meta = self.tidewater / "The Far Shore" / "takama" / "Held"
        meta.mkdir(parents=True)
        (meta / "take.png").write_text("x")
        paths = [n["path"] for n in self.main("project_status", project="Projects/Tidewater/The Far Shore")["newest"]]
        self.assertFalse(any("Held" in p for p in paths))

    def test_a_rename_reaches_room_routing(self):
        self.studio.register("agt_w", name="Maker", role="worker", world="portfolio", provider="codex", session="w")
        self.studio.rename("agt_w", "Iris")
        self.assertEqual(self.studio.book.names["agt_w"], "Iris")

    def test_a_sub_project_never_nests_two_deep(self):
        note(self.vault / "Projects" / "Umbrella")
        umbrella = self.host.robin_add_world({"folder": "Projects/Umbrella"})["id"]
        top = self.host.robin_add_world({"folder": "Projects/Tidewater"})["id"]
        worlds.edit_world(self.studio, top, {"parent": umbrella})
        child = self.main("open_project", folder="Projects/Tidewater/It's Late")
        self.assertIsNone(self.world(child["world"]).get("parent"))


# -- links and renamed folders ---------------------------------------------------------------------

class WorldBoundariesThroughLinks(Fixture):
    """More paths that try to cross a world's boundaries, through links and renamed folders."""

    def test_a_folder_swapped_for_a_link_while_it_opens_is_closed_again(self):
        outside = Path(self.trash.name) / "outside"
        outside.mkdir()
        real_room = self.studio.ensure_project_room

        def swap_then_room(world):
            os.rename(self.tidewater / "It's Late", Path(self.trash.name) / "moved")
            os.symlink(outside, self.tidewater / "It's Late")
            return real_room(world)
        self.studio.ensure_project_room = swap_then_room
        with self.assertRaises(studio_mod.ToolError):
            worlds.open_project(self.studio, self.vault, "Projects/Tidewater/It's Late", by="Robin")
        self.studio.ensure_project_room = real_room
        opened = [w for w in self.store.tables["worlds"].values() if w.get("name") == "It's Late"]
        self.assertTrue(all(w.get("closed") for w in opened))

    def test_a_parent_seat_rests_when_a_sub_world_opens_so_its_limits_are_rebuilt(self):
        top = self.host.robin_add_world({"folder": "Projects/Tidewater"})["id"]
        self.studio.register("agt_top", name="Tidewater PM", role="pm", world=top, provider="codex", session="s-top",
                             parent="agt_main")
        self.main("open_project", folder="Projects/Tidewater/It's Late")
        seat = self.studio.agent("agt_top")
        self.assertTrue(seat.get("stopped"))
        self.assertEqual(seat.get("rest"), "refresh")
        self.assertFalse(seat.get("refresh"))

    def test_a_busy_parent_seat_rests_after_its_turn(self):
        top = self.host.robin_add_world({"folder": "Projects/Tidewater"})["id"]
        self.studio.register("agt_top", name="Tidewater PM", role="pm", world=top, provider="codex", session="s-top",
                             parent="agt_main")
        self.studio.update("agt_top", busy=True)
        self.main("open_project", folder="Projects/Tidewater/It's Late")
        self.assertTrue(self.studio.agent("agt_top").get("refresh"))
        self.studio.update("agt_top", busy=False)
        self.host.check_context("agt_top", measure=lambda agent: None)
        self.assertEqual(self.studio.agent("agt_top").get("rest"), "refresh")

    def test_credentials_inside_a_closed_worlds_takama_folder_never_move(self):
        stray = self.vault / "Projects" / "Stray"
        note(stray)
        world = self.host.robin_add_world({"folder": "Projects/Stray"})["id"]
        self.host.close_world(world)
        (stray / "TAKAMA" / ".env").write_text("KEY=1")
        with self.assertRaises(studio_mod.ToolError):
            self.main("trash_file", path="Projects/Stray")
        self.assertTrue(stray.exists())

    def test_a_closed_worlds_folder_moved_and_put_back(self):
        stray = self.vault / "Projects" / "Stray"
        note(stray)
        world = self.host.robin_add_world({"folder": "Projects/Stray"})["id"]
        self.studio.ensure_project_room(world)
        self.host.close_world(world)
        op = self.main("move_file", path="Projects/Stray", to="Projects/Tidewater/Stray")["undo"]
        self.assertTrue(self.world(world)["folder"].endswith("Projects/Tidewater/Stray"))
        self.host.robin_studio("file_undo", {"op": op})
        self.assertTrue((stray / "Stray.md").exists())
        self.assertTrue(self.world(world)["folder"].endswith("Projects/Stray"))

    def test_a_linked_trash_is_never_followed(self):
        real_bin = Path(self.trash.name) / "real-bin"
        real_bin.mkdir()
        linked = Path(self.trash.name) / "linked-bin"
        os.symlink(real_bin, linked)
        note(self.vault / "Projects" / "Spare")
        with self.assertRaises(studio_mod.ToolError):
            worlds.trash_path(self.studio, self.vault, "Projects/Spare", trash=linked)
        self.assertEqual(list(real_bin.iterdir()), [])
        self.assertTrue((self.vault / "Projects" / "Spare").exists())

    def test_status_never_shows_a_link_to_a_private_file(self):
        (self.vault / "Me").mkdir()
        (self.vault / "Me" / "Me.md").write_text("private")
        takama = self.tidewater / "The Far Shore" / "TAKAMA"
        takama.mkdir(parents=True, exist_ok=True)
        os.symlink(self.vault / "Me" / "Me.md", takama / "handoff.md")
        status = self.main("project_status", project="Projects/Tidewater/The Far Shore")
        self.assertEqual(status["handoffs"], [])
        self.assertFalse(any("handoff" in n["path"] for n in status["newest"]))


if __name__ == "__main__":
    unittest.main()
