"""Drop a reference, it files itself."""
import http.client
import io
import json
import os
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path

from work import references as refs_mod
from server import owner_api
from studio import studio as studio_mod
from test_viewer import HostCase

TODAY = datetime(2026, 10, 20, 15, 0, tzinfo=timezone.utc)


class FilingSetup(HostCase):
    def setUp(self):
        super().setUp()
        self.project = self.vault / "Projects" / "Night Ferry"
        self.project.mkdir(parents=True)
        (self.project / "Night Ferry.md").write_text("---\ntype: project\n---\n\n# Night Ferry\n")
        self.studio.add_world("ferry", self.project, name="Night Ferry")
        self.now = [TODAY]
        self.trash = Path(self.tmp.name) / "Trash"
        self.desk = refs_mod.ReferenceDesk(self.studio, self.vault, host_dir=Path(self.tmp.name) / "host",
                                           trash=self.trash, clock=lambda: self.now[0])
        self.date = TODAY.astimezone().strftime("%Y-%m-%d")

    def drop(self, name, data=b"pixels", **kw):
        return self.desk.file("ferry", name, io.BytesIO(data), len(data), **kw)


# -- filing a drop ---------------------------------------------------------------------------------

class Filing(FilingSetup):
    def test_images_and_sources_go_to_their_dated_folders(self):
        image = self.drop("Ferry at dusk.JPG")
        self.assertEqual(image["path"], "Projects/Night Ferry/Input/References/" + self.date + "/Ferry at dusk.jpg")
        paper = self.drop("color-theory.pdf", b"%PDF")
        self.assertEqual(paper["folder"], "Projects/Night Ferry/Input/Sources/" + self.date)
        self.assertEqual(image["rule"], "the default for references")
        self.assertEqual(len(image["fingerprint"]), 64)

    def test_names_are_made_safe_and_never_overwrite(self):
        self.assertEqual(refs_mod.safe_name("../../.ssh/id_rsa.png"), "id_rsa.png")
        self.assertEqual(refs_mod.safe_name(".hidden.png"), "hidden.png")
        self.assertEqual(refs_mod.safe_name("a\x00b:c.PNG"), "a-b-c.png")
        self.assertEqual(refs_mod.safe_name(""), "reference")
        first = self.drop("frame.png", b"one")
        second = self.drop("frame.png", b"two")
        self.assertEqual(Path(second["path"]).name, "frame-2.png")
        self.assertEqual((self.vault / first["path"]).read_bytes(), b"one")

    def test_the_same_file_is_not_filed_twice(self):
        first = self.drop("frame.png", b"same")
        again = self.drop("copy of frame.png", b"same")
        self.assertTrue(again["duplicate"])
        self.assertEqual(again["path"], first["path"])
        self.assertFalse((self.project / "Input/References" / self.date / "copy of frame.png").exists())

    def test_every_file_gets_a_row_in_references_md(self):
        record = self.drop("frame one.png", note="the light | here")
        log = (self.vault / record["folder"] / "References.md").read_text()
        self.assertIn("type: references", log)
        self.assertIn("[frame one.png](frame%20one.png)", log)
        self.assertIn("the light \\| here", log)
        self.assertIn("`" + record["fingerprint"][:12] + "`", log)
        self.assertIn("| Finder |", log)

    def test_the_project_note_can_name_its_own_folders(self):
        (self.project / "Night Ferry.md").write_text("---\ntype: project\nreferences-folder: library/{date}\n"
                                                     "sources-folder: reading\n---\n")
        self.assertEqual(self.drop("a.png")["folder"], "Projects/Night Ferry/library/" + self.date)
        self.assertEqual(self.drop("b.md", b"# b")["folder"], "Projects/Night Ferry/reading")
        for bad in ("../Other", "/etc", ".git/hooks"):
            (self.project / "Night Ferry.md").write_text("---\nreferences-folder: " + bad + "\n---\n")
            with self.assertRaises(refs_mod.FilingError, msg=bad):
                self.drop("c.png")

    # -- refusing, undoing, moving -----------------------------------------------------------------

    def test_refusals(self):
        with self.assertRaises(refs_mod.FilingError):
            self.drop("run.sh", b"#!/bin/sh")
        with self.assertRaises(refs_mod.FilingError):
            self.desk.file("ferry", "big.mp4", io.BytesIO(b""), refs_mod.MAX_BYTES + 1)
        with self.assertRaises(refs_mod.FilingError):
            self.desk.file("ferry", "short.png", io.BytesIO(b"abc"), 10)
        with self.assertRaises(refs_mod.FilingError):
            self.desk.file("nowhere", "a.png", io.BytesIO(b"a"), 1)
        leftovers = [p.name for p in (self.project / "Input/References" / self.date).iterdir()]
        self.assertFalse([n for n in leftovers if n.startswith(".takama-upload")], "a failed upload leaves nothing")

    def test_undo_moves_the_file_to_the_trash_and_drops_its_row(self):
        record = self.drop("frame.png")
        self.desk.undo(record["id"])
        self.assertFalse((self.vault / record["path"]).exists())
        self.assertTrue((self.trash / "frame.png").exists(), "undo never deletes: the file is in the Trash")
        self.assertNotIn(record["id"], (self.vault / record["folder"] / "References.md").read_text())
        changed = self.drop("other.png", b"x")
        (self.vault / changed["path"]).write_bytes(b"edited")
        with self.assertRaises(refs_mod.FilingError):
            self.desk.undo(changed["id"])
        late = self.drop("late.png", b"late")
        self.now[0] = TODAY + timedelta(days=2)
        with self.assertRaises(refs_mod.FilingError):
            self.desk.undo(late["id"])

    def test_move_refiles_inside_the_same_project(self):
        record = self.drop("frame.png")
        moved = self.desk.move(record["id"], "Input/References/Lighting")
        self.assertEqual(moved["path"], "Projects/Night Ferry/Input/References/Lighting/frame.png")
        self.assertIn(record["id"], (self.vault / moved["folder"] / "References.md").read_text())
        self.assertNotIn(record["id"], (self.vault / record["folder"] / "References.md").read_text())
        for bad in ("../../Decisions", "/tmp", "Night Ferry.md"):
            with self.assertRaises(refs_mod.FilingError, msg=bad):
                self.desk.move(record["id"], bad)

    def test_a_link_is_recorded_without_downloading(self):
        record = self.desk.link("ferry", "https://example.com/ferry.jpg", note="the boat")
        self.assertIsNone(record["path"])
        log = (self.vault / record["folder"] / "References.md").read_text()
        self.assertIn("https://example.com/ferry.jpg", log)
        with self.assertRaises(refs_mod.FilingError):
            self.desk.link("ferry", "javascript:alert(1)")

    # -- links an agent planted --------------------------------------------------------------------

    def _protected(self):
        me = self.vault / "Me" / "Me.md"
        me.parent.mkdir(exist_ok=True)
        me.write_text("private\n")
        return me

    def test_a_linked_log_is_refused_and_the_protected_file_is_untouched(self):
        me = self._protected()
        folder = self.project / "Input/References" / self.date
        folder.mkdir(parents=True)
        os.symlink(me, folder / "References.md")
        with self.assertRaises(refs_mod.FilingError):
            self.drop("frame.png")
        self.assertEqual(me.read_text(), "private\n")
        self.assertEqual([p.name for p in folder.iterdir()], ["References.md"], "the dropped file was not left behind")

    def test_a_hard_linked_log_is_refused(self):
        me = self._protected()
        folder = self.project / "Input/References" / self.date
        folder.mkdir(parents=True)
        os.link(me, folder / "References.md")
        with self.assertRaises(refs_mod.FilingError):
            self.desk.link("ferry", "https://example.com/x")
        self.assertEqual(me.read_text(), "private\n")

    def test_undo_and_move_refuse_a_file_swapped_for_a_link(self):
        me = self._protected()
        record = self.drop("frame.png", b"private\n")
        path = self.vault / record["path"]
        path.unlink()
        os.symlink(me, path)
        for act in (lambda: self.desk.undo(record["id"]), lambda: self.desk.move(record["id"], "Input/Elsewhere")):
            with self.assertRaises(refs_mod.FilingError):
                act()
        self.assertTrue(me.is_file() and not me.is_symlink())

    def test_undo_refuses_a_parent_folder_swapped_for_a_link(self):
        record = self.drop("frame.png", b"pixels")
        elsewhere = self.vault / "Projects" / "Other"
        elsewhere.mkdir(parents=True)
        folder = self.vault / record["folder"]
        (elsewhere / "frame.png").write_bytes(b"pixels")
        os.rename(folder, folder.with_name("gone"))
        os.symlink(elsewhere, folder)
        with self.assertRaises(refs_mod.FilingError):
            self.desk.undo(record["id"])
        self.assertTrue((elsewhere / "frame.png").exists(), "nothing outside the project was trashed")

    def test_a_folder_swapped_for_a_link_after_the_check_redirects_nothing(self):
        elsewhere = self.vault / "Projects" / "Other"
        elsewhere.mkdir(parents=True)
        checked = self.desk.target_folder

        def swap_after_check(world, kind, **kw):
            folder, rule = checked(world, kind, **kw)
            folder.parent.mkdir(parents=True, exist_ok=True)
            if folder.exists():
                os.rename(folder, folder.with_name("moved-aside"))
            os.symlink(elsewhere, folder)
            return folder, rule
        self.desk.target_folder = swap_after_check
        with self.assertRaises(refs_mod.FilingError):
            self.drop("frame.png")
        with self.assertRaises(refs_mod.FilingError):
            self.desk.link("ferry", "https://example.com/x")
        self.assertEqual(list(elsewhere.iterdir()), [], "nothing was written through the link")

    def test_move_never_deletes_a_file_swapped_in_under_the_name(self):
        record = self.drop("frame.png", b"pixels")
        path = self.vault / record["path"]
        checked = self.desk._held_file

        def swap_after_check(folder_fd, rec):
            held = checked(folder_fd, rec)
            path.unlink()
            path.write_bytes(b"someone else's file")
            return held
        self.desk._held_file = swap_after_check
        with self.assertRaises(refs_mod.FilingError):
            self.desk.move(record["id"], "Input/Elsewhere")
        self.assertEqual(path.read_bytes(), b"someone else's file", "the replacement is back under its name")

    def test_undo_copies_into_a_trash_on_another_disk(self):
        record = self.drop("frame.png", b"pixels")
        self.desk._same_disk = lambda info: False
        self.desk.undo(record["id"])
        self.assertFalse((self.vault / record["path"]).exists())
        self.assertEqual((self.trash / "frame.png").read_bytes(), b"pixels")
        self.assertEqual([p.name for p in (self.vault / record["folder"]).iterdir()], ["References.md"],
                         "no private staging name is left behind")

    def test_a_file_named_like_the_log_is_filed_beside_it(self):
        record = self.drop("references.MD", b"# my notes\n")
        self.assertEqual(Path(record["path"]).name, "references-file.md")
        log = (self.vault / record["folder"] / "References.md").read_text()
        self.assertIn(record["id"], log)
        self.assertEqual((self.vault / record["path"]).read_bytes(), b"# my notes\n", "the upload is untouched")
        self.desk.undo(record["id"])

    # -- telling the lead --------------------------------------------------------------------------

    def test_announcing_references_tells_the_lead(self):
        self.studio.register("agt_pm01", name="PM", role="pm", world="ferry", provider="fake", session="p")
        record = self.drop("frame.png")
        entry = owner_api.announce_references(self.studio, self.desk, "ferry", [record["id"]])
        self.assertEqual((entry["kind"], entry["to"]), ("references", ["agt_pm01"]))
        self.assertEqual(entry["attachments"], [{"path": record["path"]}])
        self.assertEqual(entry["thread"], self.studio.project_room("ferry"))


# -- Main's inbox ----------------------------------------------------------------------------------

class DeskFiling(FilingSetup):
    """Screenshots and files for Main: world "desk" files under the desk folder."""

    def drop_desk(self, name, data=b"pixels", **kw):
        return self.desk.file("desk", name, io.BytesIO(data), len(data), **kw)

    def test_a_drop_on_main_goes_to_a_dated_inbox_under_the_desk_folder(self):
        record = self.drop_desk("Screenshot 2026-11-11 at 10.00.png", source="pasted")
        base = studio_mod.DESK_FOLDER + "/Main/Inbox/" + self.date
        self.assertEqual(record["path"], base + "/Screenshot 2026-11-11 at 10.00.png")
        self.assertEqual(record["world"], "desk")
        self.assertEqual(record["rule"], "Main's inbox, by date")
        self.assertEqual((self.vault / record["path"]).read_bytes(), b"pixels")
        self.assertIn("| pasted |", (self.vault / base / "References.md").read_text())
        self.assertEqual(self.drop_desk("paper.pdf", b"%PDF")["folder"], base)

    def test_the_same_safety_as_a_project_drop(self):
        first = self.drop_desk("shot.png", b"one")
        second = self.drop_desk("shot.png", b"two")
        self.assertEqual(Path(second["path"]).name, "shot-2.png")
        self.assertEqual((self.vault / first["path"]).read_bytes(), b"one", "never overwritten")
        self.assertTrue(self.drop_desk("copy.png", b"one")["duplicate"], "the same bytes are not filed twice")
        for bad in (("run.sh", b"#!/bin/sh", len(b"#!/bin/sh")), ("big.mp4", b"", refs_mod.MAX_BYTES + 1), ("short.png", b"abc", 10)):
            with self.assertRaises(refs_mod.FilingError, msg=bad[0]):
                self.desk.file("desk", bad[0], io.BytesIO(bad[1]), bad[2])

    def test_a_desk_folder_that_is_a_link_is_refused(self):
        target = self.vault / "Elsewhere"
        target.mkdir()
        desk = self.vault / studio_mod.DESK_FOLDER
        desk.parent.mkdir(parents=True, exist_ok=True)
        if desk.exists():
            self.skipTest("the desk folder exists as a real folder here")
        os.symlink(target, desk)
        with self.assertRaises(refs_mod.FilingError):
            self.drop_desk("a.png")
        self.assertEqual(list(target.iterdir()), [], "nothing was written through the link")

    def test_undo_moves_a_desk_drop_to_the_trash_and_drops_its_row(self):
        record = self.drop_desk("shot.png")
        self.desk.undo(record["id"])
        self.assertFalse((self.vault / record["path"]).exists())
        self.assertTrue((self.trash / "shot.png").exists())
        self.assertNotIn("shot.png", (self.vault / record["folder"] / "References.md").read_text())

    def test_a_desk_drop_can_be_attached_to_a_message_to_main(self):
        record = self.drop_desk("shot.png")
        items = self.studio._attachments([{"path": record["path"]}])
        self.assertEqual(items, [{"path": record["path"]}])

    def test_move_refiles_inside_the_desk_folder(self):
        record = self.drop_desk("shot.png")
        moved = self.desk.move(record["id"], "Main/Inbox/Kept")
        self.assertEqual(moved["folder"], studio_mod.DESK_FOLDER + "/Main/Inbox/Kept")
        self.assertTrue((self.vault / moved["path"]).is_file())


# -- the upload route ------------------------------------------------------------------------------

class UploadRoute(HostCase):
    def setUp(self):
        super().setUp()
        project = self.vault / "Projects" / "Night Ferry"
        project.mkdir(parents=True)
        (project / "Night Ferry.md").write_text("# Night Ferry\n")
        self.studio.add_world("ferry", project, name="Night Ferry")
        self.host.refs.trash = Path(self.tmp.name) / "Trash"

    def upload(self, name, data, *, token=True, origin=None, length=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=10)
        headers = {"Content-Length": str(len(data) if length is None else length)}
        if token:
            headers["Authorization"] = "Bearer " + self.host.owner_token
        if origin:
            headers["Origin"] = origin
        conn.request("POST", "/api/owner/upload?world=ferry&source=finder&name=" + name, body=data, headers=headers)
        response = conn.getresponse()
        body = json.loads(response.read() or b"{}")
        conn.close()
        return response.status, body

    def test_only_robins_page_can_upload(self):
        self.assertEqual(self.upload("a.png", b"a", token=False)[0], 401)
        self.assertEqual(self.upload("a.png", b"a", origin="https://evil.example")[0], 403)
        self.assertEqual(self.upload("a.png", b"", length=refs_mod.MAX_BYTES + 1)[0], 413)
        status, body = self.upload("Dusk%20frame.png", b"pixels",
                                   origin="http://127.0.0.1:" + str(self.server.server_address[1]))
        self.assertEqual(status, 200, body)
        self.assertTrue((self.vault / body["result"]["path"]).is_file())
        self.assertEqual(self.upload("tool.exe", b"MZ")[0], 400)


if __name__ == "__main__":
    unittest.main()
