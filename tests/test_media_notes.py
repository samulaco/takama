"""Seat-private, versioned media observations on a synthetic temporary vault."""
import base64
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
from tables import spatial
from tables import spatial_media
from studio import studio
import takama_mcp
from core import threads
from work import viewer
from core.coordination_store import CoordinationStore
from test_media_preview import jpeg_size


class MediaNotesTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.open_store()
        for world in ("w", "q"):
            folder = self.root / "Projects" / world
            folder.mkdir(parents=True)
            self.s.add_world(world, folder)
        self.s.register("a", name="A", role="pm", world="w", provider="fake")
        self.s.register("b", name="B", role="worker", world="w", provider="fake")
        self.s.register("c", name="C", role="worker", world="q", provider="fake")
        self.viewer = viewer.Viewer(self.root)
        self.path = "Projects/w/picture.jpg"
        self.file = self.root / self.path
        self.file.write_bytes(b"synthetic image")

    def open_store(self):
        self.store = CoordinationStore(self.root / "state")
        self.addCleanup(self.store.close)
        self.s = studio.Studio(self.store, threads.ThreadBook(self.store), None, None, vault=self.root)

    def call(self, name="media_notes", seat="a", **args):
        return spatial.tool(self.s, self.viewer, seat, name, args)

    def preview(self, seat="a"):
        with mock.patch("work.media_preview.image_preview", return_value=(b"jpeg", "Synthetic")):
            return self.call("preview_media", seat, paths=[self.path])["media"][0]["version"]

    def describe(self, version, text="A red square", seat="a"):
        return self.call(seat=seat, descriptions=[{"path": self.path, "version": version, "description": text}])

    def test_twenty_three_stills_to_two_sheets_then_eight_revisable_beats(self):
        if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
            self.skipTest("Local ffmpeg tools unavailable")
        folder = self.file.parent / "Frames"
        folder.mkdir()
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=navy:s=1536x2752",
                        "-frames:v", "1", str(folder / "00.jpg")], check=True, timeout=20)
        for i in range(1, 23):
            shutil.copyfile(folder / "00.jpg", folder / f"{i:02}.jpg")
        first = self.call("preview_media", folder="Projects/w/Frames")
        second = self.call("preview_media", folder="Projects/w/Frames", offset=first["next"])
        self.assertEqual((len(first["paths"]), len(second["paths"]), second["next"]), (12, 11, None))
        for page in (first, second):
            self.assertEqual(jpeg_size(base64.b64decode(page["jpeg"])), (960, 1072))
            self.call(descriptions=[{"path": r["path"], "version": r["version"], "description": "Navy frame"}
                                    for r in page["media"]])
        room = self.s.open_room("w", "Beats", ["a"])["id"]
        picks = (first["paths"] + second["paths"])[::3]
        with mock.patch("work.media_preview.image_preview", side_effect=AssertionError("No new preview")):
            self.assertTrue(all(r["description"] == "Navy frame" for r in self.call(paths=picks)["media"]))
            self.call("edit_space", room=room, note="Eight beats", ops=[
                {"op": "add", "kind": "file", "path": path, "x": i * 300, "y": 0,
                 "w": 240, "h": 340, "title": f"Beat {i+1}"} for i, path in enumerate(picks)])
            nodes = self.call("read_space", room=room)["nodes"]
            self.assertEqual(len(nodes), 8)
            self.call("edit_space", room=room, note="Move first beat", ops=[
                {"op": "set", "id": nodes[0]["id"], "y": 80}])
            self.assertEqual(self.call("read_space", room=room)["nodes"][0]["y"], 80)

    def test_note_persists_on_restart_without_decoding_and_is_not_shared(self):
        version = self.preview()
        saved = self.describe(version)
        self.assertEqual(saved["media"][0]["trust"], "agent_authored_untrusted")
        self.store.close()
        self.open_store()
        with mock.patch("work.media_preview.image_preview", side_effect=AssertionError("Must not decode")):
            result = self.call(paths=[self.path])
        self.assertEqual(result["media"][0]["description"], "A red square")
        self.assertEqual(result["media"][0]["author"], "a")
        self.assertFalse(self.call(seat="b", paths=[self.path])["media"][0]["previewed"])
        with self.assertRaises(studio.ToolError):
            self.describe(version, seat="b")

    def test_exact_preview_receipt_required_and_stale_note_hidden(self):
        before = self.call(paths=[self.path])["media"][0]["version"]
        with self.assertRaises(studio.ToolError):
            self.describe(before)
        version = self.preview()
        self.describe(version)
        self.file.write_bytes(b"changed synthetic image")
        result = self.call(paths=[self.path])["media"][0]
        self.assertFalse(result["previewed"])
        self.assertNotIn("description", result)
        with self.assertRaises(studio.ToolError):
            self.describe(version)
        new = self.preview()
        self.assertNotEqual(version, new)
        self.assertNotIn("description", self.call(paths=[self.path])["media"][0])

    def test_paths_cannot_bypass_scope_hidden_or_symlink(self):
        self.preview()
        (self.root / "Projects/q/other.jpg").write_bytes(b"other")
        hidden = self.root / "Projects/w/.hidden.jpg"
        hidden.write_bytes(b"hidden")
        alias = self.root / "Projects/w/alias.jpg"
        alias.symlink_to(self.file)
        for path in ("Projects/q/other.jpg", "Projects/w/.hidden.jpg", "Projects/w/alias.jpg",
                     "Projects/w/../q/other.jpg", "/" + self.path, "Me/secret.jpg"):
            with self.assertRaises(studio.ToolError):
                self.call(paths=[path])
        with self.assertRaises(studio.ToolError):
            self.call(seat="c", paths=[self.path])

    def test_scope_revocation_and_closed_world_are_enforced(self):
        self.preview()
        self.store.commit({"launches": {"a": {"agent": "a", "request": {"unseen": [self.path]}}}})
        with self.assertRaises(studio.ToolError):
            self.call(paths=[self.path])
        self.store.commit({"launches": {"a": None}})
        world = self.store.tables["worlds"]["w"]
        self.store.commit({"worlds": {"w": {**world, "closed": True}}})
        with self.assertRaises(studio.ToolError):
            self.call(paths=[self.path])

    def test_descriptions_are_bounded_one_line_and_batches_atomic(self):
        version = self.preview()
        for text in ("", "x" * 401, "two\nlines", "two\rlines", "tab\there", "two\u2028lines"):
            with self.assertRaises(studio.ToolError):
                self.describe(version, text)
        with self.assertRaises(studio.ToolError):
            self.call(descriptions=[{"path": self.path, "version": version, "description": "first"},
                                    {"path": self.path, "version": version, "description": "duplicate"}])
        self.assertNotIn("description", self.call(paths=[self.path])["media"][0])
        self.describe(version, "  A red square  ")
        self.assertEqual(self.call(paths=[self.path])["media"][0]["description"], "A red square")

    def test_changes_or_revocation_during_preview_do_not_create_receipts(self):
        def change(path):
            self.file.write_bytes(b"changed")
            return b"jpeg", "Synthetic"
        with mock.patch("work.media_preview.image_preview", side_effect=change):
            with self.assertRaises(studio.ToolError):
                self.call("preview_media", paths=[self.path])
        self.assertEqual(self.store.tables.get("media_observations", {}), {})

    def test_decoder_receives_immutable_copy_not_original_vault_path(self):
        def check(path):
            self.assertNotEqual(path, self.file)
            self.assertFalse(path.is_relative_to(self.root))
            self.assertEqual(path.read_bytes(), b"synthetic image")
            return b"jpeg", "Synthetic"
        with mock.patch("work.media_preview.image_preview", side_effect=check):
            self.call("preview_media", paths=[self.path])

    def test_missing_unsupported_and_large_files_are_rejected(self):
        for args in ({"paths": []}, {"paths": [self.path] * 13}, {"paths": ["missing.jpg"]},
                     {"paths": [self.path], "descriptions": []}):
            with self.assertRaises(studio.ToolError):
                self.call(**args)
        with mock.patch.object(spatial_media, "MEDIA_BYTES", 1):
            with self.assertRaises(studio.ToolError):
                self.call(paths=[self.path])

    def test_no_follow_copy_rejects_a_link_swap_after_authorization(self):
        with self.store.transaction():
            _, _, versions = spatial._media_access(self.s, self.viewer, "a", [self.path])
        replacement = self.root / "Projects/q/replacement.jpg"
        replacement.write_bytes(b"outside this seat")
        self.file.unlink()
        self.file.symlink_to(replacement)
        with self.assertRaises(studio.ToolError):
            spatial._media_copy(self.s, self.path, versions[self.path], self.root / "copy.jpg")
        self.assertFalse((self.root / "copy.jpg").exists())

    def test_receipts_are_bounded_and_decoder_errors_write_nothing(self):
        with mock.patch("work.media_preview.image_preview", side_effect=RuntimeError("Unavailable")):
            with self.assertRaises(studio.ToolError):
                self.call("preview_media", paths=[self.path])
        self.assertEqual(self.store.tables.get("media_observations", {}), {})
        with mock.patch.object(spatial_media, "MEDIA_RECORDS", 0):
            with self.assertRaises(studio.ToolError):
                self.preview()
        self.assertEqual(self.store.tables.get("media_observations", {}), {})

    def test_tool_schema_exposes_notes_and_queries_are_text_only(self):
        self.assertIn("media_notes", takama_mcp.SPATIAL_TOOLS)
        self.assertIn("media_notes", {t["name"] for t in takama_mcp.TOOLS})
        data = self.call(paths=[self.path])
        response = takama_mcp.handle({"id": 1, "method": "tools/call", "params": {"name": "media_notes"}},
                                     lambda *_: {"result": data})
        self.assertEqual(len(response["result"]["content"]), 1)
        self.assertEqual(response["result"]["content"][0]["type"], "text")
