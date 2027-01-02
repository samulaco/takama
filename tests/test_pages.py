"""The owner's marks on a PDF become a new version with real annotations; the original's bytes never change."""
import base64
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from work import annotations
from work import pages
from studio import studio
from core import threads
from work import viewer
from core.coordination_store import CoordinationStore


def pdf(*texts, rotate=0):
    """A small PDF, one 200 x 100 page for each text."""
    count = len(texts)
    kids = " ".join(str(3 + i * 2) + " 0 R" for i in range(count))
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Kids [{kids}] /Count {count} >>"]
    for i, text in enumerate(texts):
        stream = f"BT /F1 12 Tf 20 70 Td ({text}) Tj ET"
        objects += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] /Rotate {rotate} /Contents {4 + i * 2} 0 R "
                    "/Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> >>",
                    f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream"]
    out, offsets = "%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n"
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    return (out + f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n").encode()


PEN = {"kind": "pen", "page": 0, "color": "#ff5a4f", "width": 3, "points": [[.1, .1], [.5, .5], [.9, .2]]}
NOTE = {"kind": "note", "page": 1, "color": "#101318", "paper": "#ffe08a", "size": 9, "rect": [.6, .1, .3, .3], "text": "calmer here"}
NEW = {"kind": "retype", "page": 0, "color": "#000000", "paper": "#ffffff", "size": 12, "font": "Helvetica",
       "rect": [.08, .15, .6, .2], "text": "Leaves at three"}
LIGHT = {"kind": "highlight", "page": 1, "color": "#8fd0ff", "rect": [.1, .2, .4, .2]}


class PagesCase(TestCase):
    run_op = staticmethod(pages._run)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root / "Projects" / "Film"
        self.folder.mkdir(parents=True)
        self.file = self.folder / "Deck.pdf"
        self.file.write_bytes(pdf("Leaves at two", "Second page"))
        store = CoordinationStore(self.root / "state")
        self.addCleanup(store.close)
        self.s = studio.Studio(store, threads.ThreadBook(store), None, None, vault=self.root)
        self.s.add_world("film", self.folder)
        self.pages = pages.Pages(self.s, viewer.Viewer(self.root), run=self.run_op)

    def save(self, *marks, path="Projects/Film/Deck.pdf", digest=None):
        return self.pages.save({"path": path, "marks": list(marks), "hash": digest or annotations.content_hash(self.root / path)})


class Checks(PagesCase):
    """What never reaches PDFKit."""

    @staticmethod
    def run_op(op, *args, **_):
        if op == "info":
            return {"pages": [{"w": 200, "h": 100, "rotated": False}, {"w": 100, "h": 200, "rotated": True}]}
        raise AssertionError("PDFKit was asked to " + op)

    def test_bad_marks_are_refused(self):
        for bad in ({**PEN, "kind": "eval"}, {**PEN, "page": 2}, {**PEN, "page": True}, {**PEN, "points": [[.1, .1]]},
                    {**PEN, "points": [[.1, .1], [1.5, .1]]}, {**PEN, "points": [[.1, .1], [float("nan"), .1]]},
                    {**PEN, "color": "red"}, {**PEN, "width": 900}, {**LIGHT, "page": 0, "rect": [.8, .1, .4, .1]},
                    {**NEW, "text": " "}, {**NEW, "text": "x" * 2001}, {**NEW, "font": "../x"}, {**NOTE, "page": 1}, "pen"):
            with self.assertRaises(studio.ToolError, msg=str(bad)[:80]):
                self.save(bad)
        with self.assertRaises(studio.ToolError):
            self.save()
        with self.assertRaises(studio.ToolError):
            self.save(*[PEN] * (pages.MAX_MARKS + 1))

    def test_only_a_pdf_inside_the_vault(self):
        (self.folder / "Notes.md").write_text("x")
        for path in ("Projects/Film/Notes.md", "../outside.pdf", "Projects/Film/None.pdf", None):
            with self.assertRaises(studio.ToolError):
                self.pages.info(path)

    def test_a_file_that_changed_is_not_saved(self):
        with self.assertRaises(studio.Conflict):
            self.save(PEN, digest="0" * 64)

    def test_the_summary_says_where_each_mark_is(self):
        self.assertEqual(pages.summary([NOTE, {**LIGHT, "text": ""}]).split("\n"),
                         ["1. Page 2, top-right (x 60–90%, y 10–40%), note: calmer here",
                          "2. Page 2, top-left (x 10–50%, y 20–40%), highlighted"])


@skipUnless(sys.platform == "darwin" and Path("/usr/bin/osascript").exists(), "PDFKit is part of macOS")
class RealPages(PagesCase):
    def test_marks_save_as_a_new_version_and_the_original_stays(self):
        before = self.file.read_bytes()
        info = self.pages.info("Projects/Film/Deck.pdf")
        self.assertEqual([(p["w"], p["h"], p["rotated"]) for p in info["pages"]], [(200, 100, False)] * 2)
        plain = self.pages.image("Projects/Film/Deck.pdf", 0, 400)["png"]
        self.assertTrue(base64.b64decode(plain).startswith(b"\x89PNG"))
        saved = self.save(PEN, NOTE, NEW, LIGHT)
        self.assertEqual((saved["path"], saved["from"]), ("Projects/Film/Deck-v2.pdf", "Projects/Film/Deck.pdf"))
        self.assertEqual(self.file.read_bytes(), before)
        made = (self.root / saved["path"]).read_bytes()
        for subtype in (b"/Ink", b"/FreeText", b"/Square"):
            self.assertIn(subtype, made)
        self.assertNotEqual(self.pages.image(saved["path"], 0, 400)["png"], plain, "the marks show on the page")
        self.assertEqual(self.save(PEN, path=saved["path"])["path"], "Projects/Film/Deck-v3.pdf")

    def test_the_words_inside_a_box(self):
        found = self.pages.words("Projects/Film/Deck.pdf", 0, [0, .1, 1, .3])
        self.assertEqual((found["text"], found["size"]), ("Leaves at two", 12))
        self.assertIn("Helvetica", found["font"])
        left, top, width, height = found["rect"]
        self.assertTrue(.07 < left < .1 and .1 < top < .3 and .3 < width < .5 and .12 < height < .3, found["rect"])
        self.assertEqual(self.pages.words("Projects/Film/Deck.pdf", 0, [0, .7, 1, .2])["text"], "")

    def test_a_turned_page_keeps_marks_where_robin_put_them(self):
        self.file.write_bytes(pdf("Turned", rotate=90))
        self.assertEqual([(p["w"], p["h"], p["rotated"]) for p in self.pages.info("Projects/Film/Deck.pdf")["pages"]], [(100, 200, True)])
        self.assertEqual(self.pages.words("Projects/Film/Deck.pdf", 0, [.6, .05, .2, .5])["text"], "Turned")
        with self.assertRaises(studio.ToolError):
            self.save({**NEW, "page": 0})
        self.save(PEN)

    def test_a_damaged_pdf_says_so(self):
        self.file.write_bytes(b"not a pdf")
        with self.assertRaises(studio.ToolError) as caught:
            self.pages.info("Projects/Film/Deck.pdf")
        self.assertEqual(str(caught.exception), pages.CLOSED)

    def test_a_quote_in_the_file_name_is_only_a_name(self):
        odd = self.folder / "It's \"$(x)\" déjà.pdf"
        odd.write_bytes(pdf("Hello"))
        self.assertEqual(len(self.pages.info("Projects/Film/" + odd.name)["pages"]), 1)


@skipUnless(sys.platform == "darwin" and Path("/usr/bin/osascript").exists(), "PDFKit is part of macOS")
class NativeText(PagesCase):
    def setUp(self):
        super().setUp()
        try:
            self.fitz = pages.pdf_text.engine()
        except studio.ToolError as exc:
            self.skipTest(str(exc))
        self.rel = "Projects/Film/Deck.pdf"

    def selection(self, rect=None):
        return self.pages.words(self.rel, 0, rect or [.23, .24, .001, .001])

    def test_replacement_is_searchable_and_preserves_adjacent_art(self):
        fitz = self.fitz
        with fitz.open() as doc:
            page = doc.new_page(width=200, height=100)
            page.draw_rect(fitz.Rect(15, 15, 150, 45), fill=(.9, .8, .6))
            image = fitz.Pixmap(fitz.csRGB, 1, 1, bytes([0, 255, 0]), False)
            page.insert_image(fitz.Rect(100, 15, 140, 40), pixmap=image)
            page.insert_text((20, 30), "Leaves at two", fontsize=12, color=(.2, .4, .6))
            doc.new_page().insert_text((20, 30), "Other page")
            doc.save(self.file)
        before = self.file.read_bytes()
        pick = self.selection([.385, .24, .001, .001])["edit"]
        self.assertEqual((pick["text"], pick["font"], pick["size"], pick["color"]),
                         ("two", "Helvetica", 12, "#336699"))
        mark = {**pick, "kind": "replace", "page": 0, "original": "two", "text": "six"}
        saved = self.save(mark)
        self.assertIn("text replaced: six", saved["summary"])
        self.assertEqual(self.file.read_bytes(), before)
        with fitz.open(self.file) as source, fitz.open(self.root / saved["path"]) as result:
            a, b = source[0], result[0]
            self.assertFalse(b.search_for("two"))
            self.assertTrue(b.search_for("six"))
            self.assertTrue(b.search_for("Leaves at"))
            self.assertEqual(result[1].get_text(), source[1].get_text())
            for region in (fitz.Rect(15, 15, 70, 45), fitz.Rect(100, 15, 140, 40)):
                self.assertEqual(a.get_pixmap(clip=region).samples, b.get_pixmap(clip=region).samples)
            region = fitz.Rect(70, 15, 99, 45)
            self.assertNotEqual(a.get_pixmap(clip=region).samples, b.get_pixmap(clip=region).samples)
        mixed = self.save(mark, PEN)
        with fitz.open(self.root / mixed["path"]) as result:
            self.assertTrue(result[0].search_for("six"))
            self.assertFalse(result[0].search_for("two"))
            self.assertEqual([annot.type[1] for annot in result[0].annots()], ["Ink"])

    def test_stale_shifted_and_overflowing_edits_leave_no_version(self):
        edit = self.selection([.385, .24, .001, .001])["edit"]
        mark = {**edit, "kind": "replace", "page": 0, "original": "two", "text": "six"}
        shifted = list(edit["rect"])
        shifted[0] -= .015
        for extra in ({"original": "other"}, {"rect": shifted}, {"text": "Runs into other material"}):
            with self.subTest(extra=extra), self.assertRaises(studio.ToolError):
                self.save({**mark, **extra})
        with self.assertRaises(studio.ToolError):
            self.save(mark, mark)
        self.assertFalse((self.folder / "Deck-v2.pdf").exists())

    def test_horizontal_drag_selects_the_touched_words_on_one_line(self):
        found = self.selection([.32, .24, .08, .001])
        self.assertEqual(found["edit"]["text"], "at two")

    def test_multiple_lines_scans_and_rotated_pages_are_not_editable(self):
        with self.fitz.open() as doc:
            page = doc.new_page(width=200, height=100)
            page.insert_text((20, 30), "First line")
            page.insert_text((20, 48), "Second line")
            doc.new_page(width=200, height=100)
            rotated = doc.new_page(width=200, height=100)
            rotated.insert_text((20, 30), "Turned")
            rotated.set_rotation(90)
            doc.save(self.file)
        for index, rect in ((0, [0, .1, .8, .6]), (1, [.1, .2, .5, .4]), (2, [.6, .1, .2, .5])):
            with self.subTest(page=index):
                result = self.pages.words(self.rel, index, rect)
                self.assertIsNone(result["edit"])
                self.assertTrue(result["reason"])
