"""The owner edits a Word document in Aki; every save is a new version beside the original.

Only the changed paragraphs of word/document.xml are replaced, and word/styles.xml when a heading style is added.
Every other part and paragraph stays byte for byte, so spans in the original text are kept while reading.
A paragraph with anything that can't be written back safely (``REASONS``) is shown but locked.
"""
from __future__ import annotations

import copy
import difflib
import hashlib
import html
import io
import re
import zipfile
from xml.etree import ElementTree

from work import versions
from work import viewer as viewer_mod
from core.studio_base import Conflict, ToolError

MAX_BODY = 4 * 1024 * 1024        # bytes in one save request
MAX_FILE = 40 * 1024 * 1024       # bytes of the .docx
MAX_PART = 60 * 1024 * 1024       # bytes of one part, unpacked
MAX_TOTAL = 160 * 1024 * 1024     # bytes of all parts, unpacked
MAX_ENTRIES = 3000
MAX_RATIO = 250                   # unpacked / packed, for parts over a megabyte
MAX_BLOCKS = 20000
MAX_CHANGES = 6000
MAX_TEXT = 4 * 1024 * 1024        # characters in all new words of one save
MAX_DIFF = 3000                   # characters compared one by one
MAIN = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
HIGHLIGHTS = {"black", "blue", "cyan", "green", "magenta", "red", "yellow", "white", "darkBlue", "darkCyan", "darkGreen",
              "darkMagenta", "darkRed", "darkYellow", "darkGray", "lightGray"}
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
BAD_CHARS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")
BROKEN = "This Word file is damaged or protected, so it can't be opened here."
FORMAT = ("b", "i", "u", "s", "size", "color", "mark")
PLAIN = {"b": False, "i": False, "u": False, "s": False, "size": None, "color": None, "mark": None}
# The order Word requires (CT_RPr)
RPR_ORDER = ["rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike", "dstrike", "outline", "shadow", "emboss",
             "imprint", "noProof", "snapToGrid", "vanish", "webHidden", "color", "spacing", "w", "kern", "position", "sz", "szCs",
             "highlight", "u", "effect", "bdr", "shd", "fitText", "vertAlign", "rtl", "cs", "em", "lang", "eastAsianLayout",
             "specVanish", "oMath"]
PPR_COPY = {"pStyle", "keepNext", "keepLines", "numPr", "spacing", "ind", "jc", "contextualSpacing"}
HEADING_PT = {1: 32, 2: 26, 3: 24, 4: 22, 5: 22, 6: 22}   # half-points, by level
# XML element -> why its paragraph is locked
REASONS = {
    "ins": "tracked changes", "del": "tracked changes", "moveFrom": "tracked changes", "moveTo": "tracked changes",
    "pPrChange": "tracked changes", "rPrChange": "tracked changes", "sectPrChange": "tracked changes",
    "sdt": "a content control", "drawing": "a picture or shape", "pict": "a picture or shape", "object": "a picture or shape",
    "AlternateContent": "a picture or shape", "txbxContent": "a text box", "fldChar": "a field, like a page number",
    "instrText": "a field, like a page number", "fldSimple": "a field, like a page number", "footnoteReference": "a footnote",
    "endnoteReference": "a footnote", "commentReference": "a comment", "oMath": "an equation", "oMathPara": "an equation",
    "hyperlink": "a link", "sectPr": "a section break", "sym": "a special symbol", "ruby": "special text",
    "noBreakHyphen": "a special hyphen", "softHyphen": "a special hyphen", "pgNum": "a page number", "ptab": "special spacing",
    "smartTag": "special text", "customXml": "special text", "permStart": "special text", "permEnd": "special text",
    "annotationRef": "a comment", "footnoteRef": "a footnote", "endnoteRef": "a footnote",
}
KEEP_FRONT = {"bookmarkStart", "commentRangeStart"}
KEEP_BACK = {"bookmarkEnd", "commentRangeEnd"}
PASSED_OVER = KEEP_FRONT | KEEP_BACK | {"proofErr", "lastRenderedPageBreak"}
RUN_PARTS = {"w:rPr", "w:t", "w:tab", "w:br", "w:cr", "w:lastRenderedPageBreak"}


# -- reading XML -----------------------------------------------------------------------------------

TOKEN = re.compile(r'<!--.*?-->|<\?.*?\?>|<!\[CDATA\[.*?\]\]>|</([^\s>]+)\s*>'
                   r'|<([^\s/>!?]+)((?:\s+[^\s=/>]+\s*=\s*(?:"[^"]*"|\'[^\']*\'))*)\s*(/?)>', re.S)
ATTR = re.compile(r'([^\s=/>]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')


class Node:
    """One element and where its tags sit in the original text."""
    __slots__ = ("tag", "attrs", "kids", "start", "open_end", "close_start", "end")

    def __init__(self, tag, attrs, start, open_end):
        self.tag, self.attrs, self.kids = tag, attrs, []
        self.start, self.open_end, self.close_start, self.end = start, open_end, open_end, open_end

    def find(self, tag):
        return next((k for k in self.kids if k.tag == tag), None)

    def value(self, tag):
        """The ``w:val`` of a child, or None."""
        kid = self.find(tag)
        return kid.attrs.get("w:val") if kid else None

    def walk(self):
        for kid in self.kids:
            yield kid
            yield from kid.walk()


def local(tag):
    return tag.rsplit(":", 1)[-1]


def _tree(raw, prefix):
    """The elements of ``raw`` with their spans. ``prefix`` is the file's own prefix for the Word namespace; its names are read
    as ``w:name``."""
    def norm(name):
        return "w:" + name[len(prefix) + 1:] if prefix and name.startswith(prefix + ":") else name
    root = Node("", {}, 0, 0)
    stack = [root]
    for m in TOKEN.finditer(raw):
        text = m.group(0)
        if text.startswith("<![CDATA["):
            raise ToolError("This document uses a form of text that can't be edited here.")
        if text.startswith(("<!--", "<?")):
            continue
        if m.group(1):
            if len(stack) < 2:
                raise ToolError(BROKEN)
            node = stack.pop()
            node.close_start, node.end = m.start(), m.end()
            continue
        attrs = {norm(a.group(1)): html.unescape(a.group(2) if a.group(2) is not None else a.group(3))
                 for a in ATTR.finditer(m.group(3))}
        node = Node(norm(m.group(2)), attrs, m.start(), m.end())
        stack[-1].kids.append(node)
        if m.group(4):
            continue
        stack.append(node)
    if len(stack) != 1:
        raise ToolError(BROKEN)
    return root


def _inner_text(raw, node):
    return html.unescape(raw[node.open_end:node.close_start])


def _opening(raw, node):
    """The element's start tag, never self-closing."""
    text = raw[node.start:node.open_end]
    return text[:-2] + ">" if text.endswith("/>") else text


def _words(runs):
    return "".join(r["text"] for r in runs)


# -- the package -----------------------------------------------------------------------------------

def _hash(data):
    return hashlib.sha256(data).hexdigest()[:16]


def _open(data):
    """The zip, if it is an ordinary Word file: no password, macros, unsafe names or zip bomb."""
    if len(data) > MAX_FILE:
        raise ToolError("This Word file is too large to edit here (40 MB at most).")
    try:
        package = zipfile.ZipFile(io.BytesIO(data))
        infos = package.infolist()
    except (zipfile.BadZipFile, ValueError, OSError, EOFError, NotImplementedError):
        raise ToolError(BROKEN)
    if len(infos) > MAX_ENTRIES:
        raise ToolError("This Word file has too many parts to edit here.")
    names, total = set(), 0
    for info in infos:
        name = info.filename
        if info.flag_bits & 1:
            raise ToolError("This Word file is locked with a password, so it can't be edited here.")
        if name.startswith(("/", "\\")) or "\\" in name or "\x00" in name or ".." in name.split("/"):
            raise ToolError("This Word file has a part with an unsafe name, so it can't be edited here.")
        if name.lower() in names:
            raise ToolError(BROKEN)
        names.add(name.lower())
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise ToolError("This Word file is packed in a way that can't be read here.")
        total += info.file_size
        if info.file_size > MAX_PART or total > MAX_TOTAL:
            raise ToolError("This Word file unpacks to far too much to edit here.")
        if info.file_size > 1024 * 1024 and info.file_size > MAX_RATIO * max(1, info.compress_size):
            raise ToolError("This Word file is packed suspiciously tightly, so it won't be opened here.")
    if any(n.endswith("vbaproject.bin") for n in names):
        raise ToolError("This Word file contains macros, so it won't be edited here.")
    if "word/document.xml" not in names:
        raise ToolError("This is not a Word document.")
    if "[content_types].xml" in names and b"macroEnabled" in package.read("[Content_Types].xml"):
        raise ToolError("This Word file contains macros, so it won't be edited here.")
    return package


def _part(package, name):
    """A part as text, or None when the file has none. Only UTF-8 XML; a DOCTYPE is refused before the parser sees it, so
    nothing can expand."""
    try:
        info = package.getinfo(name)
    except KeyError:
        return None
    data = package.read(info)
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ToolError("This Word file stores its text in a form that can't be edited here.")
    low = data.lower()
    if b"<!doctype" in low or b"<!entity" in low:
        raise ToolError("This Word file has something in it that won't be opened here.")
    if b"encoding=" in low[:300] and b"utf-8" not in low[:300]:
        raise ToolError("This Word file stores its text in a form that can't be edited here.")
    try:
        text = data.decode("utf-8")
        ElementTree.fromstring(data)
    except (UnicodeError, ElementTree.ParseError):
        raise ToolError(BROKEN)
    return text


# -- styles ----------------------------------------------------------------------------------------

class Styles:
    """What the styles part says about names: which style is a heading, a title or a list."""

    def __init__(self, raw, prefix):
        self.raw, self.prefix = raw, prefix
        self.by_id, self.heads = {}, {}
        if raw is None:
            return
        top = _tree(raw, prefix).find("w:styles")
        for style in (top.kids if top else []):
            if style.tag != "w:style":
                continue
            sid = style.attrs.get("w:styleId", "")
            name = (style.value("w:name") or "").lower()
            ppr = style.find("w:pPr")
            self.by_id[sid] = {"name": name, "based": style.value("w:basedOn"), "numbered": bool(ppr and ppr.find("w:numPr"))}
            m = re.fullmatch(r"heading ([1-9])", name)
            if m and style.attrs.get("w:type") == "paragraph":
                self.heads.setdefault(int(m.group(1)), sid)

    def kind(self, sid):
        """('title', None), ('h', 1-9), ('list', None) or (None, None) for a paragraph style id."""
        seen = 0
        while sid and seen < 12:
            info = self.by_id.get(sid)
            if info is None:
                m = re.fullmatch(r"(?i)heading([1-9])", sid)
                if m:
                    return "h", int(m.group(1))
                return ("title", None) if sid.lower() == "title" else (None, None)
            m = re.fullmatch(r"heading ([1-9])", info["name"])
            if m:
                return "h", int(m.group(1))
            if info["name"] == "title":
                return "title", None
            if info["numbered"]:
                return "list", None
            sid, seen = info["based"], seen + 1
        return None, None


def _int(value):
    return int(value) if isinstance(value, str) and re.fullmatch(r"\d{1,4}", value) else None


# -- reading paragraphs ----------------------------------------------------------------------------

def _on(value):
    return value is None or value.lower() not in ("0", "false", "off")


def _fmt(rpr):
    """A run's formatting in the page's terms, from its w:rPr."""
    out = dict(PLAIN)
    for k in (rpr.kids if rpr else []):
        name, val = k.tag[2:] if k.tag.startswith("w:") else "", k.attrs.get("w:val")
        if name == "b":
            out["b"] = _on(val)
        elif name == "i":
            out["i"] = _on(val)
        elif name == "u":
            out["u"] = (val or "single").lower() != "none"
        elif name == "strike":
            out["s"] = _on(val)
        elif name == "sz" and val and val.isdigit():
            half = int(val)
            out["size"] = half // 2 if half % 2 == 0 else half / 2
        elif name == "color" and val and re.fullmatch(r"[0-9a-fA-F]{6}", val):
            out["color"] = "#" + val.lower()
        elif name == "highlight" and val and val != "none":
            out["mark"] = val
    return out


class OldRun:
    """A run as it stands: its words, formatting, raw properties and opening tag."""
    __slots__ = ("text", "fmt", "rpr", "open")

    def __init__(self, raw, node):
        rpr = node.find("w:rPr")
        self.fmt, self.rpr = _fmt(rpr), raw[rpr.start:rpr.end] if rpr else ""
        self.open = _opening(raw, node)
        parts = []
        for k in node.kids:
            if k.tag == "w:t":
                parts.append(_inner_text(raw, k))
            elif k.tag == "w:tab":
                parts.append("\t")
            elif k.tag in ("w:br", "w:cr"):
                parts.append("\n")
        self.text = "".join(parts)


class Para:
    """One top-level paragraph: what it says, how it looks, and whether it may be rewritten."""

    def __init__(self, doc, index, node, table, tc, top, sdt):
        raw = doc.raw
        self.id, self.node, self.table, self.tc, self.top = index, node, table, tc, top
        self.ppr = node.find("w:pPr")
        self.why = self._lock(doc, sdt)
        ppr = self.ppr or Node("w:pPr", {}, 0, 0)
        kind, level = doc.styles.kind(ppr.value("w:pStyle"))
        outline = _int(ppr.value("w:outlineLvl"))
        num = ppr.find("w:numPr")
        self.style, self.level = "text", None
        if kind == "h" or (kind is None and outline is not None and outline < 9):
            self.style = "h" + str(min(6, level or (outline + 1)))
        elif kind == "title":
            self.style = "title"
        elif kind == "list" or num and num.value("w:numId") != "0":
            self.style, self.level = "list", num and _int(num.value("w:ilvl")) or 0
        self.align = {"center": "center", "right": "right", "end": "right", "both": "justify",
                      "distribute": "justify"}.get(ppr.value("w:jc"), "left")
        self.runs = [OldRun(raw, k) for k in node.kids if k.tag == "w:r"] if not self.why else []
        self.text = "".join(r.text for r in self.runs) if not self.why else self._visible(raw)

    def _lock(self, doc, sdt):
        """Why this paragraph can't be rewritten, or None."""
        if not self.top:
            return "inside a text box"
        if sdt:
            return "inside a content control"
        for d in self.node.walk():
            name = local(d.tag)
            if name in REASONS:
                return REASONS[name]
            if name == "br" and d.attrs.get("w:type") in ("page", "column"):
                return "a page break"
        for k in self.node.kids:
            if k.tag == "w:r":
                known = all(part.tag in RUN_PARTS for part in k.kids)
            else:
                known = k.tag == "w:pPr" or local(k.tag) in PASSED_OVER
            if not known:
                return "something only Word can edit"
        return None

    def _visible(self, raw):
        out = []
        for d in self.node.walk():
            if d.tag == "w:t":
                out.append(_inner_text(raw, d))
            elif d.tag == "w:tab":
                out.append("\t")
        return "".join(out)

    def block(self):
        runs = [{"text": self.text, **PLAIN}] if self.why else _merge([{"text": r.text, **r.fmt} for r in self.runs])
        out = {"id": self.id, "style": self.style, "align": self.align, "runs": runs, "locked": bool(self.why)}
        if self.level is not None:
            out["level"] = self.level
        if self.table:
            out["table"] = self.table
        if self.why:
            out["why"] = "This paragraph has " + self.why + ", so it can't be changed here."
        return out


def _merge(runs):
    """Neighbouring runs that look the same become one; empty ones go."""
    out = []
    for r in runs:
        if not r["text"]:
            continue
        if out and all(out[-1][k] == r[k] for k in FORMAT):
            out[-1] = {**out[-1], "text": out[-1]["text"] + r["text"]}
        else:
            out.append(dict(r))
    return out


class Doc:
    """A document.xml as paragraphs. Refuses one that declares the Word namespace twice: its names could change meaning."""
    def __init__(self, package):
        raw = _part(package, "word/document.xml")
        head = re.search(r"<([A-Za-z_][\w.-]*:)?document\b[^>]*>", raw)
        m = head and re.search(r'xmlns:([A-Za-z_][\w.-]*)\s*=\s*"' + re.escape(MAIN) + '"', head.group(0))
        if not m:
            raise ToolError("This Word file is built in a way that can't be edited here.")
        self.raw, self.prefix = raw, m.group(1)
        body = _tree(raw, self.prefix).find("w:document")
        if body is None or re.search(r"\sxmlns(?::" + re.escape(self.prefix) + r")?\s*=", raw[body.open_end:]):
            raise ToolError("This Word file is built in a way that can't be edited here.")
        self.styles = Styles(_part(package, "word/styles.xml"), self.prefix)
        self.all, self.tables = [], 0
        self._visit(body, 0, None, False, [])
        self.blocks = [p for p in self.all if p.top]
        if len(self.all) > MAX_BLOCKS:
            raise ToolError("This document is too long to edit here.")

    def _visit(self, node, depth, table, sdt, cells):
        for kid in node.kids:
            if kid.tag == "w:p":
                self.all.append(Para(self, len(self.all), kid, table, cells[-1] if cells else None, depth == 0, sdt))
                self._visit(kid, depth + 1, table, sdt, cells)
            elif kid.tag == "w:tbl":
                self.tables += 1
                tid = self.tables
                for r, tr in enumerate(k for k in kid.kids if k.tag == "w:tr"):
                    for c, tc in enumerate(k for k in tr.kids if k.tag == "w:tc"):
                        self._visit(tc, depth, {"id": tid, "row": r, "cell": c}, sdt, cells + [tc])
            else:
                self._visit(kid, depth, table, sdt or kid.tag == "w:sdt", cells)


def read_bytes(data):
    return [p.block() for p in Doc(_open(data)).blocks]


def _file(viewer, path):
    if viewer is None:
        raise ToolError("Word documents need a vault")
    try:
        full = viewer.resolve(path if isinstance(path, str) else "")
    except viewer_mod.ViewerError as exc:
        raise ToolError(str(exc))
    if full.suffix.lower() != ".docx":
        raise ToolError("Only Word (.docx) files can be opened here.")
    if full.stat().st_size > MAX_FILE:
        raise ToolError("This Word file is too large to edit here (40 MB at most).")
    return full


def read(studio, viewer, path):
    """``{path, hash, blocks}`` for a file. Changes nothing."""
    full = _file(viewer, path)
    data = full.read_bytes()
    return {"path": viewer.rel(full), "hash": _hash(data), "blocks": read_bytes(data)}


# -- writing paragraphs ----------------------------------------------------------------------------

def _need(ok, message):
    if not ok:
        raise ToolError(message)


def _esc(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _clean_runs(runs):
    """The page's runs, checked and in one shape."""
    _need(isinstance(runs, list), "the runs of a paragraph are a list")
    out = []
    for r in runs:
        _need(isinstance(r, dict) and isinstance(r.get("text"), str), "each run needs its words")
        _need(not BAD_CHARS.search(r["text"]), "there is a character in these words that Word can't hold")
        size, color, mark = r.get("size"), r.get("color"), r.get("mark")
        _need(size is None or (isinstance(size, (int, float)) and not isinstance(size, bool) and 1 <= size <= 400
                               and size * 2 == int(size * 2)), "sizes run from 1 to 400 points, in halves")
        _need(color is None or (isinstance(color, str) and COLOR.match(color)), "colors look like #a1b2c3")
        _need(mark is None or mark in HIGHLIGHTS, "unknown highlight")
        for k in ("b", "i", "u", "s"):
            _need(r.get(k, False) in (True, False), "bold, italic, underline and strike are on or off")
        out.append({"text": r["text"], "b": bool(r.get("b")), "i": bool(r.get("i")), "u": bool(r.get("u")), "s": bool(r.get("s")),
                    "size": (int(size) if size == int(size) else size) if size is not None else None,
                    "color": color.lower() if color else None, "mark": mark})
    return _merge(out)


def _set_prop(children, name, make):
    """``children``, a list of (name, raw), with ``name`` set to ``make`` in Word's order, or dropped when that is None."""
    for i, (n, _) in enumerate(children):
        if n == name:
            return children[:i] + ([(name, make)] if make else []) + children[i + 1:]
    if make is None:
        return children
    rank, at = RPR_ORDER.index(name), len(children)
    for i, (n, _) in enumerate(children):
        if n not in RPR_ORDER or RPR_ORDER.index(n) > rank:
            at = i
            break
    return children[:at] + [(name, make)] + children[at:]


def _rpr_for(base, have, want, wp):
    """The run properties text for ``want``, starting from ``base``, whose formatting is ``have``."""
    if all(have[k] == want[k] for k in FORMAT):
        return base
    kids = []
    if base:
        kids = [(local(k.tag), base[k.start:k.end]) for k in _tree(base, wp).kids[0].kids]
    tag = lambda n, v=None: f"<{wp}:{n}" + (f' {wp}:val="{v}"' if v is not None else "") + "/>"
    half = want["size"] and int(round(want["size"] * 2))
    for key, name, value in (("b", "b", None), ("i", "i", None), ("s", "strike", None),
                             ("color", "color", want["color"] and want["color"][1:]), ("size", "sz", half), ("size", "szCs", half),
                             ("mark", "highlight", want["mark"]), ("u", "u", "single")):
        if have[key] != want[key]:
            kids = _set_prop(kids, name, tag(name, value) if want[key] else None)
    return f"<{wp}:rPr>" + "".join(r for _, r in kids) + f"</{wp}:rPr>" if kids else ""


def _run_xml(wp, opening, rpr, text):
    out = [opening, rpr]
    for piece in re.split(r"(\t|\n)", text):
        if piece == "\t":
            out.append(f"<{wp}:tab/>")
        elif piece == "\n":
            out.append(f"<{wp}:br/>")
        elif piece:
            out.append(f'<{wp}:t xml:space="preserve">{_esc(piece)}</{wp}:t>')
    out.append(f"</{wp}:r>")
    return "".join(out)


def _sources(old, new):
    """For each character of ``new``, the character of ``old`` whose look it takes, or -1. New characters follow the one
    before them, else the one after."""
    n, o = len(new), len(old)
    pre = 0
    while pre < min(n, o) and new[pre] == old[pre]:
        pre += 1
    suf = 0
    while suf < min(n, o) - pre and new[n - 1 - suf] == old[o - 1 - suf]:
        suf += 1
    src = [*range(pre), *[None] * (n - pre - suf), *range(o - suf, o)]
    a, b = old[pre:o - suf], new[pre:n - suf]
    if a and b and len(a) <= MAX_DIFF and len(b) <= MAX_DIFF:
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if tag == "equal":
                for k in range(i2 - i1):
                    src[pre + j1 + k] = pre + i1 + k
    last = None
    for i in range(n):
        if src[i] is None:
            src[i] = last
        else:
            last = src[i]
    nxt = None
    for i in range(n - 1, -1, -1):
        if src[i] is None:
            src[i] = nxt
        else:
            nxt = src[i]
    return [-1 if s is None else s for s in src]


def _new_runs_xml(wp, old_runs, runs):
    """The runs of a rewritten paragraph. An untouched word keeps its run properties, fonts included."""
    new_text = _words(runs)
    owner = [r for r in old_runs for _ in r.text]
    owners = [owner[s] if s >= 0 else None for s in _sources("".join(r.text for r in old_runs), new_text)]
    out, start = [], 0
    for run in runs:
        stop = start + len(run["text"])
        while start < stop:
            old, end = owners[start], start + 1
            while end < stop and owners[end] is old:
                end += 1
            rpr = _rpr_for(old.rpr if old else "", old.fmt if old else PLAIN, run, wp)
            out.append(_run_xml(wp, old.open if old else f"<{wp}:r>", rpr, new_text[start:end]))
            start = end
    return "".join(out)


def _pstyle(raw, ppr, wp, sid):
    """A paragraph's w:pPr text with its style set to ``sid``, or removed when ``sid`` is None."""
    tag = f'<{wp}:pStyle {wp}:val="{sid}"/>'
    if ppr is None or ppr.open_end == ppr.end:
        return f"<{wp}:pPr>{tag}</{wp}:pPr>" if sid else ""
    old = ppr.find("w:pStyle")
    if old:
        return raw[ppr.start:old.start] + (tag if sid else "") + raw[old.end:ppr.end]
    return raw[ppr.start:ppr.open_end] + tag + raw[ppr.open_end:ppr.end] if sid else raw[ppr.start:ppr.end]


def _heading_style(doc, level, additions):
    """The style id for a heading level. A document without one gets a plain definition in ``additions``."""
    if level in doc.styles.heads:
        return doc.styles.heads[level]
    if level in additions:
        return additions[level][0]
    _need(doc.styles.raw is not None and f"</{doc.prefix}:styles>" in doc.styles.raw,
          "This document has no heading styles to use.")
    sid = f"Heading{level}"
    if sid in doc.styles.by_id:
        sid = f"TakamaHeading{level}"
    wp = doc.prefix
    xml = (f'<{wp}:style {wp}:type="paragraph" {wp}:styleId="{sid}"><{wp}:name {wp}:val="heading {level}"/>'
           f'<{wp}:next {wp}:val="Normal"/><{wp}:qFormat/><{wp}:pPr><{wp}:keepNext/><{wp}:spacing {wp}:before="240" {wp}:after="80"/>'
           f'<{wp}:outlineLvl {wp}:val="{level - 1}"/></{wp}:pPr><{wp}:rPr><{wp}:b/><{wp}:sz {wp}:val="{HEADING_PT[level]}"/>'
           f'</{wp}:rPr></{wp}:style>')
    additions[level] = (sid, xml)
    return sid


def _style_choice(style):
    _need(style == "text" or (isinstance(style, str) and re.fullmatch(r"h[1-6]", style)), "a paragraph is text or a heading from h1 to h6")
    return style


def _paragraph_xml(doc, para, runs, style, additions):
    """A changed paragraph, whole. With no ``runs``, only its style changes."""
    raw, wp = doc.raw, doc.prefix
    node = para.node
    opening = _opening(raw, node)
    ppr_raw = raw[para.ppr.start:para.ppr.end] if para.ppr else ""
    if style is not None and style != para.style:
        _need(para.style != "list", "A list item keeps its style.")
        sid = None if style == "text" else _heading_style(doc, int(style[1]), additions)
        ppr_raw = _pstyle(raw, para.ppr, wp, sid)
    if runs is None:
        rest_from = para.ppr.end if para.ppr else node.open_end
        return opening + ppr_raw + raw[rest_from:node.close_start] + f"</{wp}:p>"
    front = "".join(raw[k.start:k.end] for k in node.kids if local(k.tag) in KEEP_FRONT)
    back = "".join(raw[k.start:k.end] for k in node.kids if local(k.tag) in KEEP_BACK)
    return opening + ppr_raw + front + _new_runs_xml(wp, para.runs, runs) + back + f"</{wp}:p>"


def _fresh_xml(doc, after, runs, style, additions):
    """A new paragraph after ``after``, with that one's layout."""
    raw, wp = doc.raw, doc.prefix
    kids = after.ppr.kids if after.ppr and not after.why else []
    if style is None:
        inner = "".join(raw[k.start:k.end] for k in kids if local(k.tag) in PPR_COPY)
    else:
        sid = None if style == "text" else _heading_style(doc, int(style[1]), additions)
        inner = (f'<{wp}:pStyle {wp}:val="{sid}"/>' if sid else "") + "".join(raw[k.start:k.end] for k in kids if k.tag == "w:jc")
    ppr = f"<{wp}:pPr>{inner}</{wp}:pPr>" if inner else ""
    return f"<{wp}:p>{ppr}{_new_runs_xml(wp, [], runs)}</{wp}:p>"


# -- saving ----------------------------------------------------------------------------------------

def _same(runs, old):
    return runs == _merge([{"text": r.text, **r.fmt} for r in old])


def apply_changes(data, changes):
    """The bytes of the .docx with ``changes`` made, and a list of (kind, paragraph id, words)."""
    _need(isinstance(changes, list) and changes, "There is nothing to save yet.")
    _need(len(changes) <= MAX_CHANGES, "That is more changes than one save can carry.")
    package = _open(data)
    doc = Doc(package)
    raw, wp = doc.raw, doc.prefix
    top = {p.id: p for p in doc.blocks}
    splices, inserts, additions, seen, removed, notes, words = [], {}, {}, set(), [], [], 0

    def paragraph(pid):
        para = top.get(pid) if isinstance(pid, int) and not isinstance(pid, bool) else None
        _need(para is not None, "That paragraph is not in this document any more.")
        return para

    for change in changes:
        _need(isinstance(change, dict), "a change is {id, runs} or {after, runs}")
        if "after" in change:
            _need(set(change) <= {"after", "runs", "style"} and "runs" in change, "a new paragraph is {after, runs, style}")
            para = paragraph(change["after"])
            runs = _clean_runs(change["runs"])
            words += len(_words(runs))
            style = _style_choice(change["style"]) if "style" in change else None
            inserts.setdefault(para.id, []).append(_fresh_xml(doc, para, runs, style, additions))
            notes.append(("new", para.id, _words(runs)))
            continue
        _need(set(change) <= {"id", "runs", "style", "remove"}, "a change is {id, runs} or {after, runs}")
        pid = change.get("id")
        para = paragraph(pid)
        _need(pid not in seen, "A paragraph can only change once in a save.")
        seen.add(pid)
        _need(not para.why, "This paragraph has " + str(para.why) + ", so it can't be changed here.")
        if change.get("remove"):
            _need(set(change) == {"id", "remove"}, "a removed paragraph has nothing else to change")
            removed.append(para)
            splices.append((para.node.start, para.node.end, ""))
            notes.append(("removed", pid, para.text))
            continue
        _need("runs" in change or "style" in change, "say what changes in the paragraph")
        runs = _clean_runs(change["runs"]) if "runs" in change else None
        style = _style_choice(change["style"]) if "style" in change else None
        if runs is not None:
            words += len(_words(runs))
            if _same(runs, para.runs):
                runs = None
        if style == para.style:
            style = None
        if runs is None and style is None:
            continue
        splices.append((para.node.start, para.node.end, _paragraph_xml(doc, para, runs, style, additions)))
        notes.append(("changed", pid, _words(runs) if runs is not None else para.text))
    _need(words <= MAX_TEXT, "That is more text than one save can carry.")
    # A table cell must keep a last paragraph
    gone = {p.node for p in removed}
    for cell in {p.tc for p in removed if p.tc is not None}:
        left = [k for k in cell.kids if k.tag != "w:tcPr" and k not in gone]
        _need(left and left[-1].tag == "w:p", "A table cell has to keep a paragraph.")
    for pid, pieces in inserts.items():
        end = top[pid].node.end
        splices.append((end, end, "".join(pieces)))
    if not splices:
        return data, []
    splices.sort(key=lambda s: s[:2])
    pieces, at = [], 0
    for start, end, new in splices:
        pieces += (raw[at:start], new)
        at = end
    swap = {"word/document.xml": "".join(pieces) + raw[at:]}
    if additions:
        styles = doc.styles.raw
        close = styles.rfind(f"</{wp}:styles>")
        swap["word/styles.xml"] = styles[:close] + "".join(x for _, x in additions.values()) + styles[close:]
    return _repack(package, swap), notes


def _repack(package, swap):
    """The same zip with some parts' text replaced; the others are copied in order, with their own settings."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as target:
        for info in package.infolist():
            body = swap[info.filename].encode("utf-8") if info.filename in swap else package.read(info)
            fresh = copy.copy(info)
            fresh.flag_bits &= ~0x08
            target.writestr(fresh, body, compress_type=info.compress_type)
    return out.getvalue()


def _expect(before, changes):
    """The paragraph texts the saved document should have, worked out from the changes alone."""
    after, removed, replaced = {}, set(), {}
    for c in changes:
        words = _words(_clean_runs(c["runs"])) if "runs" in c else None
        if "after" in c:
            after.setdefault(c["after"], []).append(words)
        elif c.get("remove"):
            removed.add(c["id"])
        elif words is not None:
            replaced[c["id"]] = words
    out = []
    for b in before:
        if b["id"] not in removed:
            out.append(replaced[b["id"]] if b["id"] in replaced else _words(b["runs"]))
        out.extend(after.get(b["id"], []))
    return out


def save(studio, viewer, body):
    """``{path, hash, changes}`` -> ``{path, from, hash, summary}``. ``hash`` must still be the file's version. The new file is
    read back and compared with the owner's words before it is kept."""
    _need(isinstance(body, dict) and set(body) == {"path", "hash", "changes"} and isinstance(body["path"], str)
          and isinstance(body["hash"], str), "give path, hash and changes")
    _file(viewer, body["path"])
    changes, notes = body["changes"], []

    def make(full):
        data = full.read_bytes()
        if _hash(data) != body["hash"]:
            raise Conflict("This file changed since you opened it. Copy your words, then open it again.")
        new, notes_ = apply_changes(data, changes)
        notes.extend(notes_)
        if not notes_:
            raise ToolError("Nothing changed, so there is nothing to save.")
        before, after = read_bytes(data), read_bytes(new)
        if [_words(b["runs"]) for b in after] != _expect(before, changes):
            raise ToolError("The saved document did not match what you wrote, so nothing was saved.")
        return new
    saved = versions.keep(studio, viewer, body["path"], body["hash"], (".docx",), make)
    return {**saved, "summary": summary(notes)}


def summary(notes):
    """What changed, in words an agent can act on without opening the file."""
    lines = []
    for kind, pid, text in notes[:30]:
        words = " ".join(text.split())
        words = (words[:140] + "…") if len(words) > 140 else words
        lines.append({"new": "Added after paragraph ", "removed": "Removed paragraph ", "changed": "Changed paragraph "}[kind]
                     + str(pid + 1) + (": " + words if kind != "removed" else ""))
    if len(notes) > 30:
        lines.append("…and " + str(len(notes) - 30) + " more.")
    return "\n".join(lines)
