"""PDF pages for the owner to mark up: draw a page, read its words, save marks and new text as a new version."""
from __future__ import annotations

import base64
import json
import re
import subprocess
import tempfile
import threading
from collections import OrderedDict
from pathlib import Path

from core.paths import ROOT
from work import annotations as annotations_mod
from work import pdf_text
from work import versions
from work import viewer as viewer_mod
from core.studio_base import ToolError

HELPER = ROOT / "pdfkit.js"
MAX_BODY = 2 * 1024 * 1024
MAX_FILE = 300 * 1024 * 1024
MAX_MARKS = 400
MAX_POINTS = 4000
MAX_WORDS = 2000
WIDTHS = (200, 2400)        # pixels
KEPT = 40                   # drawn pages remembered
COLOR = re.compile(r"^#[0-9a-f]{6}$", re.I)
FONT = re.compile(r"^[A-Za-z0-9 ,+_-]{1,80}$")
KINDS = {"pen": "drawn on", "highlight": "highlighted", "note": "note", "retype": "new words", "replace": "text replaced"}
CLOSED = "This PDF is locked or damaged, so it can't be opened here."


def _run(op, *args, timeout=40):
    """One operation of the PDFKit helper, ``pdfkit.js``."""
    try:
        done = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", str(HELPER), op, *map(str, args)],
                              capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        out = json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ToolError("PDFs can't be opened on this Mac right now.")
    if "error" in out:
        raise ToolError(CLOSED if out["error"] == "unreadable" else "This page could not be read.")
    return out


class Pages:
    def __init__(self, studio, viewer, *, run=_run):
        self.studio, self.viewer, self.run = studio, viewer, run
        self._kept = OrderedDict()
        self._lock = threading.Lock()
        self._room = threading.Semaphore(3)   # helpers at once

    def _file(self, rel):
        if self.viewer is None:
            raise ToolError("PDFs need a vault")
        try:
            full = self.viewer.resolve(rel if isinstance(rel, str) else "")
        except viewer_mod.ViewerError as exc:
            raise ToolError(str(exc))
        if full.suffix.lower() != ".pdf":
            raise ToolError("This is not a PDF.")
        stat = full.stat()
        if stat.st_size > MAX_FILE:
            raise ToolError("This PDF is too large to mark up here (300 MB at most).")
        return full, (str(full), stat.st_mtime_ns, stat.st_size)

    def _cached(self, key, make):
        """``make()``, remembered under ``key``; at most ``_room`` helpers run at a time."""
        with self._lock:
            if key in self._kept:
                self._kept.move_to_end(key)
                return self._kept[key]
        with self._room:
            value = make()
        with self._lock:
            self._kept[key] = value
            while len(self._kept) > KEPT:
                self._kept.popitem(last=False)
        return value

    def _open(self, rel):
        full, stamp = self._file(rel)
        return full, stamp, self._cached((stamp, "info"), lambda: self.run("info", full))["pages"]

    def info(self, rel):
        full, _, pages = self._open(rel)
        return {"path": self.viewer.rel(full), "hash": annotations_mod.content_hash(full), "pages": pages}

    def _page(self, rel, index):
        full, stamp, pages = self._open(rel)
        if not 0 <= index < len(pages):
            raise ToolError("That page is not in this PDF.")
        return full, stamp, pages

    def image(self, rel, index, width):
        """One page as a PNG in base64."""
        full, stamp, _ = self._page(rel, index)
        width = min(WIDTHS[1], max(WIDTHS[0], width))

        def draw():
            with tempfile.TemporaryDirectory(prefix="takama-pdf-") as folder:
                out = Path(folder) / "page.png"
                self.run("page", full, index, width, out)
                return base64.b64encode(out.read_bytes()).decode("ascii")
        return {"png": self._cached((stamp, index, width), draw)}

    def words(self, rel, index, rect):
        """The words inside a box on a page, with their font and size when the PDF says."""
        full, _, _ = self._page(rel, index)
        rect = _rect(rect)
        with self._room:
            found = self.run("words", full, index, json.dumps(rect))
            editable = pdf_text.inspect(full, index, rect)
        text, place = " ".join(str(found.get("text") or "").split())[:MAX_WORDS], found.get("rect")
        if text and place:
            u, v = max(0.0, place[0]), max(0.0, place[1])
            place = [round(n, 5) for n in (u, v, min(1.0, place[0] + place[2]) - u, min(1.0, place[1] + place[3]) - v)]
        return {"text": text, "rect": place if text else None, "font": found.get("font"),
                "size": round(float(found["size"]), 2) if found.get("size") else None, **editable}

    def save(self, body):
        """``{path, hash, marks}`` -> ``{path, from, hash, summary}`` of the new version."""
        if set(body) != {"path", "hash", "marks"} or not isinstance(body["path"], str) or not isinstance(body["hash"], str):
            raise ToolError("give path, hash and marks")
        _, _, pages = self._page(body["path"], 0)
        marks = _marks(body["marks"], pages)
        replacements = [mark for mark in marks if mark["kind"] == "replace"]
        annotations = [mark for mark in marks if mark["kind"] != "replace"]

        def write(full):
            with self._room, tempfile.TemporaryDirectory(prefix="takama-pdf-") as folder:
                folder = Path(folder)
                if replacements:
                    edited = folder / "edited.pdf"
                    pdf_text.replace(full, replacements, edited)
                    full = edited
                if annotations:
                    listed, out = folder / "marks.json", folder / "marked.pdf"
                    listed.write_text(json.dumps(annotations), encoding="utf-8")
                    self.run("mark", full, listed, out, timeout=180)
                    full = out
                return full.read_bytes()
        saved = versions.keep(self.studio, self.viewer, body["path"], body["hash"], (".pdf",), write)
        return {**saved, "summary": summary(marks)}


def _need(ok, message):
    if not ok:
        raise ToolError(message)


def _number(value, low, high, name):
    _need(not isinstance(value, bool) and isinstance(value, (int, float)) and low <= value <= high,
          name + " is out of range")
    return round(float(value), 5)


def _rect(rect):
    _need(isinstance(rect, list) and len(rect) == 4, "a place on the page is [left, top, width, height]")
    u, v, w, h = (_number(n, 0, 1, "a place on the page") for n in rect)
    _need(w > 0 and h > 0 and u + w <= 1.0001 and v + h <= 1.0001, "a mark stays on its page")
    return [u, v, w, h]


def _color(value):
    _need(isinstance(value, str) and COLOR.match(value), "colors look like #a1b2c3")
    return value


def _marks(marks, pages):
    """The page's marks, checked and in one shape."""
    _need(isinstance(marks, list) and marks, "There is nothing to save yet.")
    _need(len(marks) <= MAX_MARKS, "That is more marks than one save can carry.")
    out = []
    for m in marks:
        _need(isinstance(m, dict) and m.get("kind") in KINDS, "unknown kind of mark")
        page = m.get("page")
        _need(isinstance(page, int) and not isinstance(page, bool) and 0 <= page < len(pages), "That page is not in this PDF.")
        kind, clean = m["kind"], {"kind": m["kind"], "page": page, "color": _color(m.get("color"))}
        if kind == "pen":
            points = m.get("points")
            _need(isinstance(points, list) and 2 <= len(points) <= MAX_POINTS
                  and all(isinstance(p, list) and len(p) == 2 for p in points), "a line needs at least two points")
            clean["points"] = [[_number(n, 0, 1, "a point") for n in p] for p in points]
            clean["width"] = _number(m.get("width", 2), .25, 40, "the line's width")
        else:
            clean["rect"] = _rect(m.get("rect"))
            text = m.get("text") or ""
            _need(isinstance(text, str) and len(text) <= MAX_WORDS and "\x00" not in text, "keep each note under 2,000 characters")
            _need(text.strip() or kind == "highlight", "write something in each note")
            clean["text"] = text.strip()
        if kind in ("note", "retype"):
            _need(not pages[page].get("rotated"), "Words can't be added to a turned page; draw or highlight there.")
            clean["size"] = _number(m.get("size", 12), 2, 400, "the text size")
            clean["paper"] = _color(m.get("paper"))
            font = m.get("font")
            _need(font is None or isinstance(font, str) and FONT.match(font), "unknown font")
            clean["font"] = font
        if kind == "replace":
            original = m.get("original")
            _need(isinstance(original, str) and 0 < len(original.strip()) <= MAX_WORDS,
                  "select the original words first")
            _need(not pages[page].get("rotated") and clean["text"].isprintable(),
                  "Text edits need a single line on an unturned page.")
            clean["original"] = original
        out.append(clean)
    return out


def summary(marks):
    """The marks in words an agent can act on without opening the PDF."""
    lines = []
    for n, m in enumerate(marks, 1):
        if m["kind"] == "pen":
            xs, ys = [p[0] for p in m["points"]], [p[1] for p in m["points"]]
            u, v, w, h = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
        else:
            u, v, w, h = m["rect"]
        place = annotations_mod._area(u + w / 2, v + h / 2)
        line = (str(n) + ". Page " + str(m["page"] + 1) + ", " + place + " (x " + str(round(u * 100)) + "–" + str(round((u + w) * 100))
                + "%, y " + str(round(v * 100)) + "–" + str(round((v + h) * 100)) + "%), " + KINDS[m["kind"]])
        lines.append(line + (": " + " ".join(m["text"].split()) if m.get("text") else ""))
    return "\n".join(lines)
