"""The owner's picture edits become a new version; the original's bytes never change."""
import base64
import struct
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from work import annotations
from work import pictures
from studio import studio
from core import threads
from work import versions
from work import viewer
from core.coordination_store import CoordinationStore


def png(alpha=False):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    raw = b"\x00" + (b"\x10\x20\x30\xff" if alpha else b"\x10\x20\x30") * 2
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 1, 8, 6 if alpha else 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 40 + b"\xff\xd9"
WEBP = b"RIFF" + struct.pack("<I", 12) + b"WEBPVP8 " + b"\x00" * 8


def b64(data):
    return base64.b64encode(data).decode("ascii")


class PictureTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root / "Projects" / "Film"
        (self.folder / "TAKAMA").mkdir(parents=True)
        self.png = self.folder / "Poster.png"
        self.png.write_bytes(png())
        self.jpg = self.folder / "Photo.jpg"
        self.jpg.write_bytes(JPEG)
        store = CoordinationStore(self.root / "state")
        self.addCleanup(store.close)
        self.s = studio.Studio(store, threads.ThreadBook(store), None, None, vault=self.root)
        self.s.add_world("film", self.folder)
        self.viewer = viewer.Viewer(self.root)

    def read(self, path):
        return pictures.read(self.s, self.viewer, path)

    def save(self, path="Projects/Film/Poster.png", data=None, digest=None, **more):
        body = {"path": path, "hash": digest or annotations.content_hash(self.root / path),
                "data": b64(png(True) if data is None else data), **more}
        return pictures.save(self.s, self.viewer, body)

    def test_a_picture_is_read_with_its_version_and_type(self):
        got = self.read("Projects/Film/Poster.png")
        self.assertEqual((got["type"], got["path"]), ("image/png", "Projects/Film/Poster.png"))
        self.assertEqual(base64.b64decode(got["data"]), self.png.read_bytes())
        self.assertEqual(got["hash"], annotations.content_hash(self.png))
        self.assertEqual(self.read("Projects/Film/Photo.jpg")["type"], "image/jpeg")

    def test_a_save_is_a_new_version_and_the_original_stays(self):
        before = self.png.read_bytes()
        first = self.save()
        self.assertEqual((first["path"], first["from"]), ("Projects/Film/Poster-v2.png", "Projects/Film/Poster.png"))
        self.assertEqual(self.png.read_bytes(), before)
        self.assertEqual((self.folder / "Poster-v2.png").read_bytes(), png(True))
        self.assertEqual(self.save(first["path"])["path"], "Projects/Film/Poster-v3.png")
        self.assertEqual(self.save()["path"], "Projects/Film/Poster-v4.png")
        self.assertEqual(self.png.read_bytes(), before)

    def test_a_jpeg_that_gained_transparency_becomes_a_png_numbered_past_both(self):
        (self.folder / "Photo-v2.jpg").write_bytes(JPEG)
        (self.folder / "Photo-v3.png").write_bytes(png())
        before = self.jpg.read_bytes()
        got = self.save("Projects/Film/Photo.jpg", png(True))
        self.assertEqual(got["path"], "Projects/Film/Photo-v4.png")
        self.assertEqual(self.jpg.read_bytes(), before)
        self.assertEqual(self.save("Projects/Film/Photo.jpg", JPEG)["path"], "Projects/Film/Photo-v5.jpg")
        self.assertEqual(self.save("Projects/Film/Photo.jpg", WEBP)["path"], "Projects/Film/Photo-v6.webp")

    def test_the_bytes_must_really_be_a_picture(self):
        for bad in (b"not a picture", b"GIF89a....", b"%PDF-1.4", b"<svg></svg>", b""):
            with self.assertRaises(studio.ToolError, msg=repr(bad)):
                self.save(data=bad)
        self.assertEqual([p.name for p in self.folder.glob("Poster*")], ["Poster.png"])

    def test_bad_bodies_and_sizes_are_refused(self):
        digest = annotations.content_hash(self.png)
        for body in ({"path": "Projects/Film/Poster.png", "hash": digest},
                     {"path": "Projects/Film/Poster.png", "hash": digest, "data": b64(png()), "extra": "x"},
                     {"path": "Projects/Film/Poster.png", "hash": digest, "data": "***not base64***"},
                     {"path": "Projects/Film/Poster.png", "hash": digest, "data": 5},
                     {"path": "Projects/Film/Poster.png", "hash": digest, "data": "A" * (pictures.MAX_FILE * 2)},
                     [], None):
            with self.assertRaises(studio.ToolError, msg=str(body)[:60]):
                pictures.save(self.s, self.viewer, body)

    def test_a_picture_that_changed_is_not_saved(self):
        digest = annotations.content_hash(self.png)
        self.png.write_bytes(png(True))
        with self.assertRaises(studio.Conflict):
            self.save(digest=digest)
        self.assertEqual([p.name for p in self.folder.glob("Poster*")], ["Poster.png"])

    def test_only_pictures_inside_an_open_project(self):
        (self.folder / "Notes.md").write_text("x")
        (self.root / "Knowledge").mkdir()
        (self.root / "Knowledge" / "Pic.png").write_bytes(png())
        (self.folder / "TAKAMA" / "Own.png").write_bytes(png())
        (self.folder / "Anim.gif").write_bytes(b"GIF89a")
        for path in ("Projects/Film/Notes.md", "Projects/Film/Anim.gif", "../outside.png", "Projects/Film/None.png", None, 7):
            with self.assertRaises(studio.ToolError, msg=str(path)):
                self.read(path)
        for path in ("Projects/Film/Notes.md", "Knowledge/Pic.png", "Projects/Film/TAKAMA/Own.png"):
            with self.assertRaises(studio.ToolError, msg=path):
                pictures.save(self.s, self.viewer, {"path": path, "hash": "0" * 16, "data": b64(png())})

    def test_writing_still_saves_as_before(self):
        note = self.folder / "Script.md"
        note.write_text("one")
        got = versions.save(self.s, self.viewer, {"path": "Projects/Film/Script.md", "text": "two",
                                                  "hash": annotations.content_hash(note)})
        self.assertEqual(got["path"], "Projects/Film/Script-v2.md")
        self.assertEqual(note.read_text(), "one")
