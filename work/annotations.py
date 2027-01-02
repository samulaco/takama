"""The owner's notes on a file or a board: a passage, a place on a picture, a page or a board, or the whole file.

Record: {id, path, hash, author, kind, n, anchor, text, status, lost, created, sent, batch, world, to, thread, replies}.
``path`` is a file, or ``board:<id>``. Anchor: text {quote, prefix, suffix, position}; pin {x, y}; region {x, y, w, h};
page {x, y, words}; board {x, y, node, u, v, name, path}; file {}. Fractions are 0-1; a board's x and y are its own units.
``n`` never changes, even when another note is deleted; ``hash`` is the file's version when the note was made.
Only the host writes these. A note is a draft, then sent, answered by an agent, and resolved by the owner.
"""
from __future__ import annotations

import hashlib
import threading
from datetime import datetime, timezone

from core import messaging

TABLE = "annotations"
KINDS = ("text", "region", "pin", "file", "page", "board")
BOARD = "board:"         # starts the path of a note on a board
MAX_QUOTE = 500
MAX_CONTEXT = 32
MAX_COMMENT = 2000
MAX_WORDS = 160          # of a page's own words beside a note
MAX_PER_FILE = 500
MAX_PLAIN = 60_000       # characters the page may send as plain text
MAX_MESSAGE = 14000      # under messaging.MAX_BODY, room for attachments
MAX_REPLIES = 60
FAR = 10_000_000         # a board's furthest place
DRAFT, SENT, ANSWERED, RESOLVED, LOST = "draft", "sent", "answered", "resolved", "lost"
_LOCK = threading.RLock()


class AnnotationError(ValueError):
    """Something the owner can fix; the page shows its words."""


def _now():
    return datetime.now(timezone.utc).isoformat()


def hash_of(data):
    """``content_hash`` of bytes already read."""
    return hashlib.sha256(data).hexdigest()[:16]


def content_hash(full_path):
    """The file's version: 16 hex characters of its SHA-256."""
    digest = hashlib.sha256()
    with open(full_path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()[:16]


# -- anchors ---------------------------------------------------------------------------------------

def locate(anchor, text):
    """``(start, end)`` of a text anchor, or None when it is lost. Exact matches only: the quote with its prefix and suffix,
    else the quote alone, nearest the position hint either way."""
    quote = anchor.get("quote") or ""
    if not quote or not isinstance(text, str):
        return None
    prefix, suffix = anchor.get("prefix") or "", anchor.get("suffix") or ""
    hint = anchor.get("position") or 0
    found, at = [], text.find(quote)
    while at != -1:
        found.append(at)
        at = text.find(quote, at + 1)
    if not found:
        return None

    def near(starts):
        return min(starts, key=lambda s: (abs(s - hint), s))

    full = [s for s in found if text[:s].endswith(prefix) and text.startswith(suffix, s + len(quote))]
    start = near(full or found)
    return start, start + len(quote)


def _fraction(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
        raise AnnotationError(name + " is a fraction of the image, 0 to 1")
    return round(float(value), 4)


def clean_anchor(kind, anchor):
    """The stored anchor for a request, or an AnnotationError."""
    anchor = anchor if isinstance(anchor, dict) else {}
    if kind == "file":
        return {}
    if kind == "text":
        quote = anchor.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            raise AnnotationError("select some words to comment on")
        position = anchor.get("position", 0)
        if isinstance(position, bool) or not isinstance(position, int) or position < 0:
            raise AnnotationError("a text position is a character offset")
        prefix, suffix = anchor.get("prefix") or "", anchor.get("suffix") or ""
        if not isinstance(prefix, str) or not isinstance(suffix, str):
            raise AnnotationError("the words around a passage are text")
        return {"quote": quote[:MAX_QUOTE], "prefix": prefix[-MAX_CONTEXT:], "suffix": suffix[:MAX_CONTEXT],
                "position": position}
    if kind == "pin":
        return {"x": _fraction(anchor.get("x"), "x"), "y": _fraction(anchor.get("y"), "y")}
    if kind == "page":
        words = " ".join(str(anchor.get("words") or "").split())
        return {"x": _fraction(anchor.get("x"), "x"), "y": _fraction(anchor.get("y"), "y"), "words": words[:MAX_WORDS]}
    if kind == "board":
        out = {}
        for key in ("x", "y"):
            value = anchor.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not -FAR <= value <= FAR:
                raise AnnotationError("a place on a board is x and y")
            out[key] = round(float(value), 1)
        node = anchor.get("node")
        if isinstance(node, str) and 0 < len(node) <= 160:
            out.update(node=node, u=_fraction(anchor.get("u"), "u"), v=_fraction(anchor.get("v"), "v"))
        return out
    if kind == "region":
        out = {k: _fraction(anchor.get(k), k) for k in ("x", "y", "w", "h")}
        if out["w"] <= 0 or out["h"] <= 0 or out["x"] + out["w"] > 1.0001 or out["y"] + out["h"] > 1.0001:
            raise AnnotationError("a box has some size and stays inside the image")
        return out
    raise AnnotationError("a comment is on a passage, a place, or the whole file")


def kinds_for(file_kind):
    """Which comment kinds a board, or a file of this viewer kind, takes."""
    if file_kind == "board":
        return ("board",)
    if file_kind == "html":
        return ("page", "file")
    if file_kind in ("markdown", "text"):
        return ("text", "file")
    if file_kind == "image":
        return ("pin", "region", "file")
    return ("file",)


# -- the agent's message ---------------------------------------------------------------------------

def _area(x, y):
    """Where a point falls, in words: "top-left", "centre"."""
    h = "left" if x < 1 / 3 else "right" if x >= 2 / 3 else "centre"
    v = "top" if y < 1 / 3 else "bottom" if y >= 2 / 3 else "middle"
    if v == "middle":
        return "centre" if h == "centre" else h
    return v if h == "centre" else v + "-" + h


def _pct(value):
    return str(round(value * 100))


def _words(text):
    return " ".join(str(text).split())


def describe(record, *, lost=False):
    """The start of one comment's line: what it is on."""
    kind, anchor = record["kind"], record["anchor"]
    if kind == "text":
        quote = _words(anchor["quote"])
        prefix = _words(anchor.get("prefix") or "")[-24:].lstrip()
        line = "On “" + quote + "”"
        if prefix:
            line += " (after “…" + prefix + "”)"
        if lost:
            line += " (that passage has since changed or gone)"
        return line
    if kind == "pin":
        return "On the image, a pin at " + _area(anchor["x"], anchor["y"]) + " (x " + _pct(anchor["x"]) + "%, y " + _pct(anchor["y"]) + "%)"
    if kind == "region":
        x, y, w, h = anchor["x"], anchor["y"], anchor["w"], anchor["h"]
        return ("On the image, a box at " + _area(x + w / 2, y + h / 2) + " (x " + _pct(x) + "–" + _pct(x + w) +
                "%, y " + _pct(y) + "–" + _pct(y + h) + "%)")
    if kind == "page":
        words = anchor.get("words")
        return ("On the page" + (", at “" + words + "”" if words else "") + " (x " + _pct(anchor["x"]) + "%, y "
                + _pct(anchor["y"]) + "% down)")
    if kind == "board":
        if "node" not in anchor:
            return "On an empty place (x " + str(round(anchor["x"])) + ", y " + str(round(anchor["y"])) + ")"
        name, path = anchor.get("name"), anchor.get("path")
        return ("On " + ("“" + name + "”" if name else "the object " + anchor["node"]) + " at " + _area(anchor["u"], anchor["v"])
                + " (x " + _pct(anchor["u"]) + "%, y " + _pct(anchor["v"]) + "%)" + (", `" + path + "`" if path else ""))
    return "On the whole file"


def review_message(path, records, *, lost_ids=(), title=None):
    """One file's or board's section of a review: a headline and a numbered line for each comment."""
    count = len(records)
    lines = [(title or "Review of `" + path + "`") + " — " + str(count) + (" comment" if count == 1 else " comments")]
    for record in sorted(records, key=lambda r: r["n"]):
        body = str(record["text"]).strip().replace("\n", "\n   ")
        lines.append(str(record["n"]) + ". " + describe(record, lost=record["id"] in lost_ids) + ": " + body)
    return "\n".join(lines)


def first_anchor(record):
    """The first comment as a thread entry's ``about``: ``{quote}``, ``{region}`` or nothing."""
    anchor = record["anchor"]
    if record["kind"] == "text":
        return {"quote": _words(anchor["quote"])[:MAX_QUOTE]}
    if record["kind"] == "pin":
        return {"region": [anchor["x"], anchor["y"], 0, 0]}
    if record["kind"] == "region":
        return {"region": [anchor["x"], anchor["y"], anchor["w"], anchor["h"]]}
    return {}


# -- the store -------------------------------------------------------------------------------------

def _comment(text):
    text = text.strip() if isinstance(text, str) else ""
    if not text:
        raise AnnotationError("write the comment first")
    if len(text) > MAX_COMMENT:
        raise AnnotationError("a comment is at most " + str(MAX_COMMENT) + " characters")
    return text


class Book:
    """The comments table. Only a draft can be edited or deleted; only one that was sent can be answered or resolved."""

    def __init__(self, store):
        self.store = store

    def all(self):
        return self.store.tables.get(TABLE, {})

    def get(self, ann_id):
        record = self.all().get(ann_id) if isinstance(ann_id, str) else None
        if record is None:
            raise AnnotationError("no such comment")
        return record

    def for_path(self, path):
        return sorted((r for r in self.all().values() if r["path"] == path), key=lambda r: r["n"])

    def for_world(self, world):
        return sorted((r for r in self.all().values() if r.get("world") == world), key=lambda r: r["created"])

    def numbered(self, path, n):
        """The comment with this number on this file or board."""
        for record in self.for_path(path):
            if record["n"] == n:
                return record
        raise AnnotationError("no note " + str(n) + " there")

    def drafts(self, path):
        return [r for r in self.for_path(path) if r["status"] == DRAFT]

    def add(self, path, current_hash, file_kind, kind, anchor, text, *, world=None):
        if kind not in KINDS:
            raise AnnotationError("a comment is on a passage, a place, or the whole file")
        if kind not in kinds_for(file_kind):
            raise AnnotationError("this kind of file takes " + " or ".join(kinds_for(file_kind)) + " comments")
        text, anchor = _comment(text), clean_anchor(kind, anchor)
        with _LOCK:
            existing = self.for_path(path)
            if len(existing) >= MAX_PER_FILE:
                raise AnnotationError("this file has the most comments it can take")
            record = {"id": messaging.new_id("ann"), "path": path, "hash": current_hash, "author": "robin", "kind": kind,
                      "n": existing[-1]["n"] + 1 if existing else 1, "anchor": anchor, "text": text,
                      "status": DRAFT, "lost": False, "created": _now(), "sent": None, "batch": None,
                      "world": world, "to": [], "thread": None, "replies": []}
            self.store.commit({TABLE: {record["id"]: record}})
            return record

    def edit(self, ann_id, text):
        text = _comment(text)
        with _LOCK:
            record = self.get(ann_id)
            if record["status"] != DRAFT:
                raise AnnotationError("that comment was already sent")
            record = {**record, "text": text}
            self.store.commit({TABLE: {ann_id: record}})
            return record

    def delete(self, ann_id):
        with _LOCK:
            record = self.get(ann_id)
            if record["status"] != DRAFT:
                raise AnnotationError("that comment was already sent")
            self.store.commit({TABLE: {ann_id: None}})
            return record

    def resolve(self, ann_id, resolved):
        with _LOCK:
            record = self.get(ann_id)
            if record["status"] == DRAFT:
                raise AnnotationError("send the review first; only a sent comment is resolved")
            replies = record.get("replies") or []
            open_as = ANSWERED if replies and replies[-1]["from"] != "robin" else SENT
            record = {**record, "status": RESOLVED if resolved else open_as}
            self.store.commit({TABLE: {ann_id: record}})
            return record

    def reply(self, ann_id, sender, text, file=None):
        """Add an answer. An agent's makes the note answered; the owner's opens it again."""
        text = _comment(text)
        with _LOCK:
            record = self.get(ann_id)
            if record["status"] == DRAFT:
                raise AnnotationError("that note was not sent yet")
            replies = list(record.get("replies") or [])
            if len(replies) >= MAX_REPLIES:
                raise AnnotationError("this note has the most answers it can take")
            replies.append({"from": sender, "text": text, "at": _now(), **({"file": file} if file else {})})
            record = {**record, "replies": replies, "status": SENT if sender == "robin" else ANSWERED}
            self.store.commit({TABLE: {ann_id: record}})
            return record

    def hand_to(self, ann_id, to, thread):
        """A sent note has new readers, who were written to in ``thread``."""
        with _LOCK:
            record = {**self.get(ann_id), "to": list(to), "thread": thread}
            self.store.commit({TABLE: {ann_id: record}})
            return record

    def mark_sent(self, ids, batch, *, to=(), thread=None):
        with _LOCK:
            at = _now()
            changes = {}
            for ann_id in ids:
                record = self.get(ann_id)
                if record["status"] == DRAFT:
                    changes[ann_id] = {**record, "status": SENT, "sent": at, "batch": batch, "to": list(to),
                                       "thread": thread}
            if changes:
                self.store.commit({TABLE: changes})
            return list(changes.values())

    def relocate(self, path, text, version):
        """Find this file's text comments again and save changed ``lost`` flags: ``{id: (start, end) or None}``. A comment made on
        this ``version`` of the file is never lost."""
        with _LOCK:
            places, changes = {}, {}
            for record in self.for_path(path):
                if record["kind"] != "text":
                    continue
                place = locate(record["anchor"], text)
                places[record["id"]] = place
                lost = place is None and record["hash"] != version
                if lost != bool(record.get("lost")):
                    changes[record["id"]] = {**record, "lost": lost}
            if changes:
                self.store.commit({TABLE: changes})
            return places


def counts(store):
    """For each project, its notes that are not sent, wait for an agent, or were answered by one."""
    out = {}
    for record in store.tables.get(TABLE, {}).values():
        if record.get("world") and record["status"] != RESOLVED:
            entry = out.setdefault(record["world"], {DRAFT: 0, SENT: 0, ANSWERED: 0})
            entry[record["status"]] += 1
    return out


def view(record, places, current_hash):
    """A record for the page: ``status`` is "lost" when an unresolved comment's place is gone, ``range`` is its place in the
    plain text, ``current`` says it was made on this version of the file."""
    out = dict(record)
    out["lost"] = bool(record.get("lost"))
    out["status"] = LOST if out["lost"] and record["status"] != RESOLVED else record["status"]
    place = places.get(record["id"])
    out["range"] = list(place) if place else None
    out["current"] = record["hash"] == current_hash
    out["was_sent"] = record["sent"] is not None
    return out
