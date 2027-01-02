"""Dated boards: frames on a canvas for one work session or checkpoint each (kind ``section``).

A board fills left to right and top to bottom, and grows. The next one goes to its right. What lies in a board is found by
place: whatever has its middle there. The page places what the owner adds by the same rules (``ui/dated-model.js``).
"""
from __future__ import annotations

from core.studio_base import _now_iso
from tables.spatial_base import _require, _text

KIND = "section"
PAD, GAP, BETWEEN = 40, 140, 28
WIDTH, HEIGHT = 1600, 640
ROOM = 2400  # the height kept free below a new board, for it to grow into
LISTED = 40
GEO = ("x", "y", "w", "h")


def _solid(nodes):
    return [n for n in nodes if n["kind"] not in ("arrow", "stroke")]


def newest_first(nodes):
    boards = [(str(n.get("at", "")), i, n) for i, n in enumerate(nodes) if n["kind"] == KIND]
    return [n for _, _, n in sorted(boards, key=lambda b: b[:2], reverse=True)]


def inside(board, nodes):
    def middle_in(n):
        x, y = n["x"] + n["w"] / 2, n["y"] + n["h"] / 2
        return board["x"] <= x <= board["x"] + board["w"] and board["y"] <= y <= board["y"] + board["h"]
    return [n for n in nodes if n["kind"] != KIND and middle_in(n)]


def check(n):
    """The fields of a board an agent adds or changes."""
    _require(n.keys() <= {"kind", "title", *GEO}, "A section takes a title, and x, y, w and h")
    _text(n.get("title"), 120, "title")
    _require(all(type(n[k]) in (int, float) and abs(n[k]) <= 10_000_000 for k in GEO if k in n), "x, y, w and h are numbers")
    return n


def start(n, nodes):
    """A new board, dated now, right of the last one and level with it, past anything in the way."""
    n = {**check(n), "at": _now_iso(), "w": n.get("w", WIDTH), "h": n.get("h", HEIGHT)}
    if "x" in n and "y" in n:
        return n
    solid = _solid(nodes)
    if not solid:
        return {**n, "x": -n["w"] / 2, "y": -n["h"] / 2}
    boards = [b for b in solid if b["kind"] == KIND]
    last = max(boards, key=lambda b: b["x"] + b["w"]) if boards else None
    y = last["y"] if last else min(o["y"] for o in solid)
    x = (last["x"] + last["w"] if last else max(o["x"] + o["w"] for o in solid)) + GAP
    while True:
        taken = [o for o in solid if x < o["x"] + o["w"] and x + n["w"] > o["x"] and y < o["y"] + o["h"] and y + ROOM > o["y"]]
        if not taken:
            return {**n, "x": x, "y": y}
        x = max(o["x"] + o["w"] for o in taken) + GAP


def spot(board, nodes, w, h):
    """The next free place in a board, in reading order. The board grows to hold it, and widens for something wide when
    nothing stands beside it."""
    held = [n for n in _solid(inside(board, nodes)) if n["kind"] != "callout"]
    if w > board["w"] - 2 * PAD and not any(o["x"] >= board["x"] + board["w"] for o in _solid(nodes)):
        board["w"] = w + 2 * PAD
    left, right = board["x"] + PAD, board["x"] + board["w"] - PAD
    x, y = _next(held, w, h, left, right, board["y"] + PAD)
    board["h"] = max(board["h"], round(y + h + PAD - board["y"]))
    return x, y


def _next(held, w, h, left, right, top):
    if not held:
        return left, top
    last, low = held[-1], max(n["y"] + n["h"] for n in held)
    x, y = last["x"] + last["w"] + BETWEEN, last["y"]
    lowest_row = not any(n["y"] >= last["y"] + last["h"] for n in held)
    free = not any(x < n["x"] + n["w"] and x + w > n["x"] and y < n["y"] + n["h"] and y + h > n["y"] for n in held)
    if lowest_row and free and x + w <= right:
        return x, y
    return left, low + BETWEEN


def grow(nodes):
    """Make each board as tall as what lies in it."""
    for board in newest_first(nodes):
        low = max((n["y"] + n["h"] for n in _solid(inside(board, nodes))), default=board["y"]) + PAD
        if low > board["y"] + board["h"]:
            board["h"] = round(low - board["y"])


def listing(nodes):
    """The boards as an agent reads them, newest first."""
    return [{"id": b["id"], "title": b.get("title") or "No name yet", "started": b.get("at", ""), "things": len(inside(b, nodes))}
            for b in newest_first(nodes)[:LISTED]]


def for_reading(nodes, asked, one=None):
    """What a reader gets: one board with what is in it and the comments on that, or the canvas without what is in its
    older boards. What the owner asked about is never left out."""
    boards = newest_first(nodes)
    if one is not None:
        board = next((b for b in boards if b["id"] == one), None)
        _require(board, "No section with that id on this canvas")
        ids = {board["id"], *(n["id"] for n in inside(board, nodes))}
        return [n for n in nodes if n["id"] in ids or n["kind"] == "callout" and (n.get("anchor") or {}).get("id") in ids]
    older = {n["id"] for b in boards[1:] for n in inside(b, nodes)} - set(asked)
    return [n for n in nodes if n["id"] not in older]
