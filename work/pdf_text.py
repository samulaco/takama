"""Replace text inside a PDF: a selection on one line, in a standard font, with clear space around it.

``inspect`` says whether the words under a box can be edited; ``replace`` writes the new file. Both need the optional
PyMuPDF package in ``.venv/aki-pdf``.
"""
from __future__ import annotations

import importlib
import math
import re
import sys
from collections import Counter
from dataclasses import dataclass

from core.paths import ROOT
from core.studio_base import ToolError

_LOCAL_PACKAGE = ROOT / ".venv" / "aki-pdf"
_FONTS = {
    "Helvetica": "helv", "Helvetica-Bold": "hebo",
    "Helvetica-Oblique": "heit", "Helvetica-BoldOblique": "hebi",
    "Times-Roman": "tiro", "Times-Bold": "tibo",
    "Times-Italic": "tiit", "Times-BoldItalic": "tibi",
    "Courier": "cour", "Courier-Bold": "cobo",
    "Courier-Oblique": "coit", "Courier-BoldOblique": "cobi",
}
_UNAVAILABLE = "PDF text editing needs the local PyMuPDF package. Drawing and notes are available."
_UNSAFE = "Select a single line in a supported font with clear space around the text."


def engine():
    if _LOCAL_PACKAGE.is_dir() and str(_LOCAL_PACKAGE) not in sys.path:
        sys.path.append(str(_LOCAL_PACKAGE))
    try:
        return importlib.import_module("pymupdf")
    except ImportError as exc:
        raise ToolError(_UNAVAILABLE) from exc


def _page(doc, index):
    """One page of a PDF that is not locked, repaired, signed or rotated."""
    if doc.needs_pass or doc.is_repaired:
        raise ToolError("Locked or repaired PDFs can't be edited.")
    if doc.get_sigflags() > 0:
        raise ToolError("Signed PDFs can't be edited.")
    page = doc[index]
    if page.rotation:
        raise ToolError("Text editing is unavailable on rotated pages.")
    return page


def _rect(fitz, page, normalized):
    x, y, w, h = normalized
    return fitz.Rect(x * page.rect.width, y * page.rect.height,
                     (x + w) * page.rect.width, (y + h) * page.rect.height)


def _bounds(fitz, chars):
    box = fitz.Rect(chars[0]["bbox"])
    for char in chars[1:]:
        box |= fitz.Rect(char["bbox"])
    return box


def _spans(fitz, page):
    """Every (line, span) with letters on a page."""
    data = page.get_text("rawdict", flags=fitz.TEXTFLAGS_RAWDICT & ~fitz.TEXT_PRESERVE_IMAGES)
    return [(line, span) for block in data["blocks"] for line in block.get("lines", [])
            for span in line["spans"] if span["chars"]]


@dataclass
class Selection:
    """The words found: what the page shows of them, where they start, and the boxes to clear."""
    edit: dict
    origin: tuple
    masks: list


def _select(fitz, page, normalized, spans, *, exact=False):
    """The one stretch of words under a box, or a ToolError when it can't be edited safely. ``exact`` needs the very box an
    earlier selection returned; a box of .001 by .001 is a click."""
    area = _rect(fitz, page, normalized)
    click = not exact and normalized[2:] == [.001, .001]
    middle = (area.tl + area.br) / 2
    selected = []
    for line, span in spans:
        chars = span["chars"]
        hits = []
        for word in re.finditer(r"\S+", "".join(char["c"] for char in chars)):
            box = _bounds(fitz, chars[word.start():word.end()])
            if click:
                hit = middle in box
            elif exact:
                hit = (box.tl + box.br) / 2 in area
            else:
                hit = box.intersects(area)
            if hit:
                hits.append(word)
        if hits:
            selected.append((line, span, chars[hits[0].start():hits[-1].end()]))
    if not selected:
        raise ToolError("No selectable text here. Click a word or drag across words on one line.")
    if len(selected) != 1:
        raise ToolError(_UNSAFE)
    line, span, chars = selected[0]
    bbox = _bounds(fitz, chars)
    font = span["font"]
    if (font not in _FONTS or line["wmode"] or line["dir"] != (1.0, 0.0)
            or span.get("alpha", 255) != 255 or bbox.is_empty or not page.rect.contains(bbox)):
        raise ToolError(_UNSAFE)
    left, top = bbox.x0 / page.rect.width, bbox.y0 / page.rect.height
    rect = [round(n, 5) for n in (left, top, bbox.width / page.rect.width, bbox.height / page.rect.height)]
    if exact and rect != normalized:
        raise ToolError("The selected words have changed. Select them again.")
    origin = chars[0]["origin"]
    if any(abs(char["origin"][1] - origin[1]) > .1 for char in chars):
        raise ToolError(_UNSAFE)
    masks = []
    for char in chars:
        if char["c"].isspace():
            continue
        box = fitz.Rect(char["bbox"])
        if box.is_empty:
            raise ToolError(_UNSAFE)
        inset = min(.2, box.width / 4, box.height / 4)
        masks.append(fitz.Rect(box.x0 + inset, box.y0 + inset, box.x1 - inset, box.y1 - inset))
    picked = {id(char) for char in chars}
    others = (fitz.Rect(char["bbox"]) for _, other in spans for char in other["chars"]
              if id(char) not in picked and not char["c"].isspace())
    if any(other.intersects(bbox) and any(other.intersects(mask) for mask in masks) for other in others):
        raise ToolError(_UNSAFE)
    text = "".join(char["c"] for char in chars)
    edit = {"text": text, "rect": rect, "font": font, "size": round(span["size"], 2),
            "color": f"#{span['color']:06x}", "bold": "Bold" in font,
            "italic": "Italic" in font or "Oblique" in font}
    return Selection(edit, origin, masks)


def inspect(full, index, rect):
    """``{edit, reason}``: the words that can be edited under ``rect``, or why there are none."""
    try:
        fitz = engine()
        with fitz.open(full) as doc:
            page = _page(doc, index)
            return {"edit": _select(fitz, page, rect, _spans(fitz, page)).edit, "reason": None}
    except ToolError as exc:
        return {"edit": None, "reason": str(exc)}
    except (RuntimeError, ValueError, IndexError):
        return {"edit": None, "reason": "This page could not be inspected for editable text."}


def _letters(spans):
    """How often each letter stands on the page, to check that nothing else changed."""
    return Counter(char["c"] for _, span in spans for char in span["chars"] if not char["c"].isspace())


def _replace_page(fitz, page, marks):
    """Clear and rewrite the marked words of one page, then check that every other letter is still there."""
    spans = _spans(fitz, page)
    before = _letters(spans)
    changes = []
    used = []
    for mark in marks:
        selected = _select(fitz, page, mark["rect"], spans, exact=True)
        original = selected.edit["text"]
        if original != mark["original"]:
            raise ToolError("The selected words have changed. Select them again.")
        box = _rect(fitz, page, mark["rect"])
        if any(box.intersects(other) for other in used):
            raise ToolError("The text edits overlap. Remove one and select the words again.")
        used.append(box)
        font = _FONTS[selected.edit["font"]]
        size = selected.edit["size"]
        text = mark["text"]
        face = fitz.Font(font)
        if not all(face.has_glyph(ord(char)) and 32 <= ord(char) <= 126 for char in text):
            raise ToolError("Use basic Latin characters to replace text in this PDF.")
        if not math.isfinite(size) or selected.origin[0] + face.text_length(text, fontsize=size) > box.x1 + .1:
            raise ToolError("The new text is too wide for the selected words. Shorten it or select a wider phrase.")
        color = tuple(int(selected.edit["color"][i:i + 2], 16) / 255 for i in (1, 3, 5))
        changes.append((selected, text, font, size, color))
        before.subtract(char for char in original if not char.isspace())
        before.update(char for char in text if not char.isspace())
        for mask in selected.masks:
            page.add_redact_annot(mask, fill=False, cross_out=False)
    page.apply_redactions(images=0, graphics=0, text=0)
    for selected, text, font, size, color in changes:
        page.insert_text(selected.origin, text, fontname=font, fontsize=size, color=color)
    if _letters(_spans(fitz, page)) != +before:
        raise ToolError("This layout could not be edited without affecting other text.")


def replace(full, marks, output):
    fitz = engine()
    by_page = {}
    for mark in marks:
        by_page.setdefault(mark["page"], []).append(mark)
    try:
        with fitz.open(full) as doc:
            for index, edits in by_page.items():
                page = _page(doc, index)
                if any(annot.type[0] == fitz.PDF_ANNOT_REDACT for annot in page.annots() or []):
                    raise ToolError("This page already contains pending redactions.")
                _replace_page(fitz, page, edits)
            doc.save(output, garbage=4, deflate=True)
    except (RuntimeError, ValueError, IndexError) as exc:
        raise ToolError("The PDF could not be edited safely.") from exc
