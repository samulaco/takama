"""The owner edits a Word document: words and marks change, everything else stays, the original is never written."""
import io
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from work import annotations
from work import documents
from studio import studio
from core import threads
from work import viewer
from core.coordination_store import CoordinationStore

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
HEAD = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document xmlns:w="' + W + '" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
        'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" mc:Ignorable="w14"><w:body>')
TAIL = '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/></w:sectPr></w:body></w:document>'
STYLES = ('<?xml version="1.0" encoding="UTF-8"?><w:styles xmlns:w="' + W + '">'
          '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
          '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/></w:style>'
          '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/></w:style>'
          '<w:style w:type="paragraph" w:styleId="Bullet"><w:name w:val="List Bullet"/><w:pPr><w:numPr><w:numId w:val="1"/></w:numPr></w:pPr></w:style>'
          '</w:styles>')
TYPES = ('<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
         '<Default Extension="xml" ContentType="application/xml"/>'
         '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
RELS = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
FONT = '<w:rFonts w:ascii="Georgia" w:hAnsi="Georgia"/>'


# -- building a document ---------------------------------------------------------------------------

def run(text, props=""):
    return '<w:r>' + ('<w:rPr>' + props + '</w:rPr>' if props else '') + '<w:t xml:space="preserve">' + text + '</w:t></w:r>'


def para(*runs, ppr=""):
    return '<w:p>' + ('<w:pPr>' + ppr + '</w:pPr>' if ppr else '') + "".join(runs) + '</w:p>'


BODY = "".join([
    para(run("The Night Ferry", FONT), ppr='<w:pStyle w:val="Title"/>'),
    para(run("Opening", FONT), ppr='<w:pStyle w:val="Heading1"/><w:jc w:val="center"/>'),
    para(run("Leaves at ", FONT), run("two", FONT + '<w:b/><w:color w:val="ff0000"/><w:sz w:val="28"/>'),
         run(" &amp; stays late.", FONT + '<w:highlight w:val="yellow"/>')),
    para(run("First stop"), ppr='<w:pStyle w:val="Bullet"/><w:numPr><w:ilvl w:val="1"/><w:numId w:val="1"/></w:numPr>'),
    '<w:tbl><w:tblPr/><w:tblGrid/><w:tr><w:tc><w:tcPr/>' + para(run("Cell A")) + '</w:tc><w:tc><w:tcPr/>' + para(run("Cell B")) + para(run("Cell B2")) + '</w:tc></w:tr></w:tbl>',
    para(run("See "), '<w:hyperlink r:id="rId9">' + run("the site") + '</w:hyperlink>'),
    para(run("Page "), '<w:r><w:fldChar w:fldCharType="begin"/></w:r>', '<w:r><w:instrText>PAGE</w:instrText></w:r>'),
    para('<w:r><w:drawing><wp:inline xmlns:wp="x"/></w:drawing></w:r>', run("caption")),
    para('<w:bookmarkStart w:id="0" w:name="mark"/>', run("Tabbed\tline"), '<w:bookmarkEnd w:id="0"/>'),
    para(),
])


def docx(body=BODY, extra=None, styles=STYLES, comment=None):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", TYPES)
        z.writestr("_rels/.rels", RELS)
        z.writestr("word/document.xml", HEAD + body + TAIL)
        if styles:
            z.writestr("word/styles.xml", styles)
        z.writestr("docProps/core.xml", "<core>kept</core>")
        z.writestr("word/media/image1.png", b"\x89PNG-not-really" * 10)
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return out.getvalue()


def parts(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {i.filename: z.read(i) for i in z.infolist()}


def plain(text, **kw):
    return {"text": text, "b": False, "i": False, "u": False, "s": False, "size": None, "color": None, "mark": None, **kw}


class DocCase(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root / "Projects" / "Film"
        self.folder.mkdir(parents=True)
        self.file = self.folder / "Script.docx"
        self.file.write_bytes(docx())
        store = CoordinationStore(self.root / "state")
        self.addCleanup(store.close)
        self.s = studio.Studio(store, threads.ThreadBook(store), None, None, vault=self.root)
        self.s.add_world("film", self.folder)
        self.viewer = viewer.Viewer(self.root)

    def read(self, path="Projects/Film/Script.docx"):
        return documents.read(self.s, self.viewer, path)

    def save(self, *changes, path="Projects/Film/Script.docx", digest=None):
        return documents.save(self.s, self.viewer, {"path": path, "changes": list(changes),
                                                    "hash": digest or annotations.content_hash(self.root / path)})

    def block(self, n, path="Projects/Film/Script.docx"):
        return next(b for b in self.read(path)["blocks"] if b["id"] == n)


# -- reading ---------------------------------------------------------------------------------------

class Reading(DocCase):
    def test_styles_formatting_and_tables(self):
        blocks = {b["id"]: b for b in self.read()["blocks"]}
        self.assertEqual([blocks[i]["style"] for i in (0, 1, 2, 3)], ["title", "h1", "text", "list"])
        self.assertEqual(blocks[1]["align"], "center")
        self.assertEqual(blocks[3]["level"], 1)
        self.assertEqual(blocks[2]["runs"], [plain("Leaves at "), plain("two", b=True, size=14, color="#ff0000"),
                                               plain(" & stays late.", mark="yellow")])
        self.assertEqual(blocks[4]["table"], {"id": 1, "row": 0, "cell": 0})
        self.assertEqual(blocks[6]["table"], {"id": 1, "row": 0, "cell": 1})
        self.assertEqual(blocks[10]["runs"], [plain("Tabbed\tline")])
        self.assertFalse(blocks[4]["locked"])

    def test_what_cannot_be_written_back_is_locked_with_its_words(self):
        blocks = {b["id"]: b for b in self.read()["blocks"]}
        for n, why, text in ((7, "a link", "See the site"), (8, "a field", "Page "), (9, "a picture", "caption")):
            self.assertTrue(blocks[n]["locked"], n)
            self.assertIn(why, blocks[n]["why"])
            self.assertEqual(blocks[n]["runs"][0]["text"], text)
        self.assertEqual(self.read()["blocks"][-1]["runs"], [])

    def test_tracked_changes_equations_footnotes_and_controls_are_locked(self):
        body = "".join([
            para('<w:ins w:id="1" w:author="a">' + run("new") + '</w:ins>'),
            para(run("x"), '<w:r><w:footnoteReference w:id="2"/></w:r>'),
            para('<m:oMath xmlns:m="m"><m:r><m:t>x</m:t></m:r></m:oMath>'),
            '<w:sdt><w:sdtContent>' + para(run("inside")) + '</w:sdtContent></w:sdt>',
            para(run("fine")),
        ])
        self.file.write_bytes(docx(body))
        got = [(b["locked"], b.get("why", "")) for b in self.read()["blocks"]]
        self.assertTrue(all(lock for lock, _ in got[:4]))
        self.assertIn("tracked changes", got[0][1])
        self.assertIn("footnote", got[1][1])
        self.assertIn("equation", got[2][1])
        self.assertIn("content control", got[3][1])
        self.assertFalse(got[4][0])

    def test_another_prefix_for_word_still_reads(self):
        data = docx().replace(b"x", b"x")
        raw = parts(data)["word/document.xml"].decode().replace("w:", "ww:").replace("xmlns:w=", "xmlns:ww=")
        changed = dict(parts(data), **{"word/document.xml": raw.encode()})
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for k, v in changed.items():
                z.writestr(k, v)
        self.file.write_bytes(out.getvalue())
        self.assertEqual(self.block(2)["runs"][1], plain("two", b=True, size=14, color="#ff0000"))


# -- saving ----------------------------------------------------------------------------------------

class Saving(DocCase):
    def test_a_new_version_beside_the_original_and_the_original_is_untouched(self):
        before = self.file.read_bytes()
        runs = [plain("Leaves at "), plain("three", b=True, size=14, color="#ff0000"), plain(" & stays late.", mark="yellow")]
        saved = self.save({"id": 2, "runs": runs})
        self.assertEqual((saved["path"], saved["from"]), ("Projects/Film/Script-v2.docx", "Projects/Film/Script.docx"))
        self.assertEqual(self.file.read_bytes(), before)
        self.assertIn("three", saved["summary"])
        self.assertEqual(self.save({"id": 0, "runs": [plain("Ferry")]}, path=saved["path"])["path"], "Projects/Film/Script-v3.docx")
        made = self.block(2, saved["path"])["runs"]
        self.assertEqual(made, runs)

    def test_untouched_parts_and_paragraphs_stay_byte_for_byte(self):
        before = parts(self.file.read_bytes())
        self.save({"id": 2, "runs": [plain("Leaves at "), plain("three", b=True, size=14, color="#ff0000"), plain(" & stays late.", mark="yellow")]})
        after = parts((self.folder / "Script-v2.docx").read_bytes())
        self.assertEqual(list(after), list(before))
        for name in before:
            if name != "word/document.xml":
                self.assertEqual(after[name], before[name], name)
        old, new = before["word/document.xml"].decode(), after["word/document.xml"].decode()
        self.assertTrue(new.startswith(old[:old.index("<w:body>")]), "the root tag and every namespace stay")
        cut = old.index("Leaves at"), old.index("stays late.")
        self.assertEqual(new[:old.rindex("<w:p>", 0, cut[0])], old[:old.rindex("<w:p>", 0, cut[0])])
        self.assertEqual(new[new.index("<w:p>", new.index("stays late.")):], old[old.index("<w:p>", cut[1]):])

    def test_an_untouched_word_keeps_its_font_and_new_words_take_their_neighbours(self):
        runs = [plain("Leaves at "), plain("two", b=True, size=14, color="#ff0000"), plain(" or three", mark="yellow"), plain(" & stays late.", mark="yellow")]
        self.save({"id": 2, "runs": runs})
        raw = parts((self.folder / "Script-v2.docx").read_bytes())["word/document.xml"].decode()
        self.assertGreaterEqual(raw.count(FONT), 3)
        self.assertIn('<w:r><w:rPr>' + FONT + '<w:b/><w:color w:val="ff0000"/><w:sz w:val="28"/></w:rPr><w:t xml:space="preserve">two</w:t></w:r>', raw)
        self.assertEqual(self.block(2, "Projects/Film/Script-v2.docx")["runs"],
                         [plain("Leaves at "), plain("two", b=True, size=14, color="#ff0000"), plain(" or three & stays late.", mark="yellow")])

    def test_bold_size_colour_highlight_underline_strike_are_written_in_order(self):
        self.save({"id": 10, "runs": [plain("Tabbed", b=True, i=True, u=True, s=True, size=18.5, color="#00ff80", mark="cyan"), plain("\tline")]})
        raw = parts((self.folder / "Script-v2.docx").read_bytes())["word/document.xml"].decode()
        self.assertIn('<w:b/><w:i/><w:strike/><w:color w:val="00ff80"/><w:sz w:val="37"/><w:szCs w:val="37"/><w:highlight w:val="cyan"/><w:u w:val="single"/>', raw)
        self.assertIn('<w:bookmarkStart w:id="0" w:name="mark"/>', raw)
        self.assertIn('<w:bookmarkEnd w:id="0"/>', raw)
        again = self.block(10, "Projects/Film/Script-v2.docx")["runs"]
        self.assertEqual(again[0], plain("Tabbed", b=True, i=True, u=True, s=True, size=18.5, color="#00ff80", mark="cyan"))
        self.assertEqual(again[1]["text"], "\tline")

    def test_words_are_escaped(self):
        self.save({"id": 0, "runs": [plain("A <b> & \"c\" ]]> ")]})
        self.assertEqual(self.block(0, "Projects/Film/Script-v2.docx")["runs"][0]["text"], 'A <b> & "c" ]]> ')

    def test_new_paragraphs_headings_and_removals(self):
        self.save({"id": 6, "remove": True}, {"id": 2, "style": "h1"}, {"id": 1, "style": "text"},
                  {"after": 3, "runs": [plain("Second stop", b=True)]}, {"after": 3, "runs": [plain("Third")], "style": "text"},
                  {"after": 4, "runs": [plain("In the cell")]})
        blocks = self.read("Projects/Film/Script-v2.docx")["blocks"]
        texts = [(b["style"], "".join(r["text"] for r in b["runs"])) for b in blocks]
        self.assertEqual(texts[:4], [("title", "The Night Ferry"), ("text", "Opening"), ("h1", "Leaves at two & stays late."), ("list", "First stop")])
        self.assertEqual(texts[4:7], [("list", "Second stop"), ("text", "Third"), ("text", "Cell A")])
        self.assertEqual(texts[7][1], "In the cell")
        self.assertNotIn("Cell B2", [t for _, t in texts])
        self.assertTrue(blocks[4]["runs"][0]["b"])

    def test_a_heading_style_is_added_when_the_document_has_none(self):
        self.save({"id": 2, "style": "h2"})
        parts_ = parts((self.folder / "Script-v2.docx").read_bytes())
        self.assertIn('w:styleId="Heading2"', parts_["word/styles.xml"].decode())
        self.assertEqual(self.block(2, "Projects/Film/Script-v2.docx")["style"], "h2")
        self.assertEqual(parts_["word/styles.xml"].decode().count("<w:style "), 5)

    def test_locked_paragraphs_cannot_change_but_can_be_written_after(self):
        for change in ({"id": 7, "runs": [plain("x")]}, {"id": 8, "remove": True}, {"id": 9, "style": "h1"}):
            with self.assertRaises(studio.ToolError):
                self.save(change)
        self.save({"after": 9, "runs": [plain("after the picture")]})
        self.assertEqual("".join(r["text"] for r in self.read("Projects/Film/Script-v2.docx")["blocks"][10]["runs"]), "after the picture")

    def test_a_table_cell_keeps_a_paragraph(self):
        with self.assertRaises(studio.ToolError):
            self.save({"id": 4, "remove": True})
        self.save({"id": 6, "remove": True}, {"id": 4, "runs": [plain("Cell A!")]})

    def test_bad_changes_are_refused(self):
        bad = ({"id": 99, "runs": [plain("x")]}, {"id": True, "runs": []}, {"id": 0}, {"after": 99, "runs": []},
               {"id": 0, "runs": [{"text": "x", "color": "red"}]}, {"id": 0, "runs": [{"text": "x", "size": 0}]},
               {"id": 0, "runs": [{"text": "x", "size": 11.3}]}, {"id": 0, "runs": [{"text": "x", "mark": "pink"}]},
               {"id": 0, "runs": [{"text": "x\x00"}]}, {"id": 0, "runs": "x"}, {"id": 0, "style": "h9"},
               {"id": 3, "style": "h1"}, {"id": 0, "remove": True, "runs": []}, "x", {"id": 0, "runs": [], "oops": 1})
        for change in bad:
            with self.assertRaises(studio.ToolError, msg=str(change)):
                self.save(change)
        with self.assertRaises(studio.ToolError):
            self.save({"id": 0, "runs": [plain("a")]}, {"id": 0, "runs": [plain("b")]})
        with self.assertRaises(studio.ToolError):
            self.save()
        self.assertEqual([p.name for p in self.folder.iterdir()], ["Script.docx"])

    def test_a_file_that_changed_is_not_saved(self):
        with self.assertRaises(studio.Conflict):
            self.save({"id": 0, "runs": [plain("x")]}, digest="0" * 16)

    def test_nothing_new_is_not_saved(self):
        with self.assertRaises(studio.ToolError):
            self.save({"id": 0, "runs": [plain("The Night Ferry")]})

    def test_only_a_docx_inside_an_open_project(self):
        (self.folder / "Notes.md").write_text("x")
        (self.root / "Elsewhere").mkdir()
        (self.root / "Elsewhere" / "Other.docx").write_bytes(docx())
        for path in ("Projects/Film/Notes.md", "../outside.docx", "Projects/Film/None.docx", None):
            with self.assertRaises(studio.ToolError):
                self.read(path)
        with self.assertRaises(studio.ToolError):
            self.save({"id": 0, "runs": [plain("x")]}, path="Elsewhere/Other.docx")

    def test_a_word_file_without_a_prefix_for_word_is_refused(self):
        self.file.write_bytes(Refusing._with_document(None, (HEAD + BODY + TAIL).replace('xmlns:w="', 'xmlns:z="', 1)))
        with self.assertRaises(studio.ToolError):
            self.read()


# -- refusing --------------------------------------------------------------------------------------

class Refusing(DocCase):
    def refused(self, data, word=None):
        self.file.write_bytes(data)
        with self.assertRaises(studio.ToolError) as caught:
            self.read()
        if word:
            self.assertIn(word, str(caught.exception))

    def test_not_a_zip_or_not_word(self):
        self.refused(b"not a zip at all", "damaged")
        self.refused(b"PK\x03\x04junk" * 20, "damaged")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("hello.txt", "hi")
        self.refused(out.getvalue(), "not a Word document")

    def test_macros_dtds_and_encodings(self):
        self.refused(docx(extra={"word/vbaProject.bin": b"x"}), "macros")
        self.refused(self._with_document('<!DOCTYPE w [<!ENTITY a "bbb">]>' + HEAD + BODY + TAIL), "won't be opened")
        self.refused(self._with_document(HEAD + "<w:p><w:r><w:t>&a;</w:t></w:r></w:p>" + TAIL), "damaged")
        self.refused(self._with_document((HEAD + BODY + TAIL).encode("utf-16")), "form")

    def _with_document(self, xml):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", TYPES)
            z.writestr("word/document.xml", xml)
        return out.getvalue()

    def test_a_macro_content_type_is_refused(self):
        self.refused(self._with_types(TYPES.replace("document.main", "document.macroEnabled.main")), "macros")

    def _with_types(self, types):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("[Content_Types].xml", types)
            z.writestr("word/document.xml", HEAD + BODY + TAIL)
        return out.getvalue()

    def test_zip_bombs_and_unsafe_names(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("word/document.xml", HEAD + BODY + TAIL)
            z.writestr("big.bin", b"\0" * (80 * 1024 * 1024))
        self.refused(out.getvalue())
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("word/document.xml", HEAD + BODY + TAIL)
            z.writestr("pad.bin", b"\0" * (30 * 1024 * 1024))
        self.refused(out.getvalue(), "tightly")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("word/document.xml", HEAD + BODY + TAIL)
            for i in range(documents.MAX_ENTRIES + 1):
                z.writestr(f"p{i}", b"")
        self.refused(out.getvalue(), "too many")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("word/document.xml", HEAD + BODY + TAIL)
            z.writestr("../evil.xml", b"x")
        self.refused(out.getvalue(), "unsafe")

    def test_a_password_protected_zip_is_refused(self):
        data = bytearray(docx())
        for sig, off in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
            at = 0
            while (at := bytes(data).find(sig, at)) != -1:
                data[at + off] |= 1
                at += 4
        self.refused(bytes(data), "password")


# -- opening in macOS ------------------------------------------------------------------------------

@skipUnless(sys.platform == "darwin" and shutil.which("textutil"), "textutil is part of macOS")
class WithWord(DocCase):
    def test_macos_opens_what_was_saved(self):
        self.save({"id": 2, "runs": [plain("Leaves at "), plain("three", b=True), plain(" & stays late.", mark="yellow")]},
                  {"after": 3, "runs": [plain("Second stop")]}, {"id": 1, "style": "h1"})
        for name, want in (("Script.docx", "Leaves at two"), ("Script-v2.docx", "Leaves at three & stays late.")):
            done = subprocess.run(["textutil", "-convert", "txt", "-stdout", str(self.folder / name)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn(want, done.stdout)
        self.assertIn("Second stop", done.stdout)
