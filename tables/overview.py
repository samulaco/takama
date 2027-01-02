"""What a project opens on: a page its agents and the owner compose together from blocks.

Live blocks show the project as it is now and hold nothing; the others carry what someone put there. Only its maker
changes a block, and what the owner kept stays in its place.
"""
from __future__ import annotations

import time

from tables.commons import _show
from tables.spatial_base import HEX, _require, _seat, _text, _validate, _visible_file, _world
from core.studio_base import _now_iso

LIVE = ("needs", "crew", "agreed", "views", "open", "shared", "latest")
MADE = ("words", "picture", "colors", "drawing")
SIZES = ("small", "half", "wide")
BLOCKS, OPS, HISTORY = 12, 12, 12
LIGHTS, VOICES = ("below", "above", "left", "right", "around"), ("sans", "serif", "rounded", "mono")
STEPS, WINDOW = 8, 600  # one agent's steps in so many seconds
FIRST = ("needs", "open", "latest", "crew", "views", "agreed", "shared")  # before anyone arranged the page


def _page(t, world):
    return t.get("overviews", {}).get(world) or {"blocks": [{"id": k, "kind": k, "size": "half"} for k in FIRST], "history": [], "step": 0}


def _block(data, file_ok):
    """What one block holds, checked."""
    kind = data.get("kind")
    _require(kind in LIVE + MADE, "Choose a kind: " + ", ".join(MADE + LIVE))
    out = {"kind": kind, "size": data.get("size", "half")}
    _require(out["size"] in SIZES, "Sizes are " + ", ".join(SIZES))
    fields = {"words": {"text", "title"}, "picture": {"path", "title"}, "colors": {"items", "title"}, "drawing": {"show"}}.get(kind, set())
    _require(set(data) <= {"kind", "size", *fields}, kind + " takes " + (", ".join(sorted(fields)) or "only a size"))
    if data.get("title"):
        _text(data["title"], 80, "title")
        out["title"] = " ".join(data["title"].split())
    if kind == "words":
        _text(data.get("text"), 400, "text")
        out["text"] = data["text"].strip()
    elif kind == "picture":
        _require(isinstance(data.get("path"), str) and data["path"].lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"))
                 and file_ok(data["path"]), "Choose a picture of this project that you can see")
        out["path"] = data["path"]
    elif kind == "colors":
        items = data.get("items")
        _require(isinstance(items, list) and 2 <= len(items) <= 8 and all(isinstance(c, str) and HEX.fullmatch(c) for c in items),
                 "Give 2 to 8 #rrggbb colors")
        out["items"] = list(items)
    elif kind == "drawing":
        out["show"] = _show(data.get("show"))
        _require(out["show"], "Give the drawing in show")
    return out


def _mood(data):
    """The air around a project: its sky, where the light comes from and the voice of its headline."""
    _require(set(data) <= {"sky", "light", "voice"} and data, "A mood takes sky, light and voice")
    out = {}
    if "sky" in data:
        _require(isinstance(data["sky"], list) and 1 <= len(data["sky"]) <= 3 and all(isinstance(c, str) and HEX.fullmatch(c) for c in data["sky"]),
                 "Give 1 to 3 #rrggbb colors for the sky")
        out["sky"] = list(data["sky"])
    for key, known in (("light", LIGHTS), ("voice", VOICES)):
        if key in data:
            _require(data[key] in known, key + " is one of " + ", ".join(known))
            out[key] = data[key]
    return out


def _move(blocks, block, before):
    rest = [b for b in blocks if b["id"] != block["id"]]
    if before is None:
        return rest + [block]
    at = next((i for i, b in enumerate(rest) if b["id"] == before), None)
    _require(at is not None, "No block with that id to put it before")
    return rest[:at] + [block] + rest[at:]


def _kept_still(old, new):
    """Whether the blocks the owner kept are at the same places as before."""
    place = lambda blocks: {b["id"]: i for i, b in enumerate(blocks) if b.get("kept")}
    return place(old) == place(new)


def _settle(old, new):
    """Put what the owner kept back at its place, and let the rest flow around it."""
    if _kept_still(old, new):
        return new
    out = [b for b in new if not b.get("kept")]
    for i, b in enumerate(old):
        if b.get("kept"):
            out.insert(min(i, len(out)), b)
    return out


def _save(store, world, page, blocks, by, name, note, mood):
    """Store the new page, with the one before it in its history."""
    was = {"blocks": page["blocks"], **{k: page[k] for k in ("by", "name", "note", "at", "mood") if k in page}}
    store.commit({"overviews": {world: {"blocks": blocks, **({"mood": mood} if mood else {}), "by": by, "name": name, "note": note, "at": _now_iso(), "step": page["step"] + 1,
                                        "history": (page["history"] + [was])[-HISTORY:]}}})


def tool(studio, viewer, agent_id, args):
    """An agent looks at its project's page, or arranges it with a few operations."""
    _validate(args, 48 * 1024)
    _require(set(args) <= {"action", "ops", "note"} and args.get("action") in ("look", "arrange"), "Choose look or arrange")
    store = studio.store
    with store.transaction():
        seat, world = _seat(studio, agent_id)
        _require(world != "desk", "An overview belongs to a project")
        t = store.tables
        _world(t, world)
        page = _page(t, world)
        file_ok = _visible_file(studio, viewer, seat)
        if args["action"] == "look":
            shown = [b if b["kind"] != "picture" or file_ok(b["path"]) else {k: b[k] for k in ("id", "kind", "size")} for b in page["blocks"]]
            return {"blocks": [{**b, "yours": b.get("by") == agent_id} for b in shown], "mood": page.get("mood") or "not set", "last": {k: page[k] for k in ("name", "note", "at") if k in page},
                    "kinds": {"made": MADE, "live": LIVE}, "sizes": SIZES}
        ops = args.get("ops")
        _require(isinstance(ops, list) and 1 <= len(ops) <= OPS, "Give 1 to 12 ops")
        _text(args.get("note"), 200, "note")
        recent = [at for at in t.get("overview_steps", {}).get(agent_id, []) if time.time() - at < WINDOW]
        _require(len(recent) < STEPS, "Enough changes for now. Let the others see this one")
        blocks, mood = list(page["blocks"]), page.get("mood")
        for i, op in enumerate(ops):
            _require(isinstance(op, dict) and op.get("op") in ("add", "change", "move", "remove", "mood"), "Use add, change, move, remove or mood")
            verb, before = op["op"], op.get("before")
            if verb == "mood":
                _require(not (mood or {}).get("kept"), "Robin kept the mood as it is")
                mood = {**(mood or {}), **_mood({k: v for k, v in op.items() if k != "op"}), "by": agent_id, "name": seat["name"]}
                continue
            data = {k: v for k, v in op.items() if k not in ("op", "id", "before")}
            if verb == "add":
                _require("id" not in op, "A new block gets its own id")
                block = _block(data, file_ok)
                _require(len(blocks) < BLOCKS, "This page is full. Take something away first")
                _require(block["kind"] not in LIVE or all(b["kind"] != block["kind"] for b in blocks), "That live block is already here")
                blocks = _move(blocks, {**block, "id": "o" + str(store.sequence + 1) + "-" + str(i), "by": agent_id, "name": seat["name"]}, before)
                continue
            block = next((b for b in blocks if b["id"] == op.get("id")), None)
            _require(block, "No block with that id")
            _require(not block.get("kept"), "Robin kept that one as it is")
            if verb == "move":
                _require(set(data) <= {"size"}, "Move takes before and size")
                _require(data.get("size", "half") in SIZES, "Sizes are " + ", ".join(SIZES))
                blocks = _move(blocks, {**block, **data}, before)
                continue
            _require(block.get("by") == agent_id or block["kind"] in LIVE and verb == "remove", "Only its maker changes that. Add your own beside it")
            if verb == "remove":
                _require(not data and before is None, "Remove takes an id")
                blocks = [b for b in blocks if b["id"] != block["id"]]
            else:
                new = {**_block({"kind": block["kind"], "size": block["size"], **data}, file_ok), "id": block["id"], "by": agent_id, "name": seat["name"]}
                blocks = [new if b["id"] == block["id"] else b for b in blocks]
        blocks = _settle(page["blocks"], blocks)
        note = " ".join(args["note"].split())
        if blocks != page["blocks"] or mood != page.get("mood"):
            _save(store, world, page, blocks, agent_id, seat["name"], note, mood)
            store.commit({"overview_steps": {agent_id: recent + [time.time()]}})
            studio.note(seat["name"] + " on the overview: " + note[:120], agent=agent_id, world=world)
        return {"blocks": [{k: b[k] for k in ("id", "kind", "size")} for b in blocks]}


def view(t, world):
    page = _page(t, world)
    return {"world": world, **{k: page[k] for k in ("blocks", "by", "name", "note", "at", "step", "mood") if k in page}, "back": len(page["history"])}


def owner(studio, body):
    """The owner keeps, moves, resizes or removes a block, writes one, or takes the last step back."""
    _validate(body, 16 * 1024)
    act = body.get("overview")
    _require(set(body) == {"overview"} and isinstance(act, dict) and len(act) <= 2, "Give a project and one action")
    store = studio.store
    with store.transaction():
        t, world = store.tables, act.get("world")
        _world(t, world)
        _require(world != "desk", "An overview belongs to a project")
        page = _page(t, world)
        verb = next((k for k in act if k != "world"), None)
        if verb is None:
            return view(t, world)
        give = act[verb]
        blocks, mood = list(page["blocks"]), page.get("mood")
        if verb == "undo":
            _require(give == page["step"], "The page changed. Look again first")
            _require(page["history"], "There is nothing before this")
            was = page["history"][-1]
            store.commit({"overviews": {world: {**was, "history": page["history"][:-1], "step": page["step"] + 1}}})
            return view(store.tables, world)
        _require(isinstance(give, dict), "Choose one action")
        if verb == "write":
            _require(set(give) <= {"text", "size"}, "Give the words")
            _require(len(blocks) < BLOCKS, "This page is full. Take something away first")
            blocks.insert(0, {**_block({"kind": "words", **give}, lambda p: False), "id": "o" + str(store.sequence + 1), "by": "robin", "name": "You"})
            note = "Wrote on the page"
        elif verb == "mood":
            _require(mood, "There is no mood to change")
            _require(give == {"clear": True} or set(give) == {"keep"} and type(give["keep"]) is bool, "Keep the mood or clear it")
            if "clear" in give:
                mood, note = None, "Cleared the mood"
            else:
                mood, note = {**{k: v for k, v in mood.items() if k != "kept"}, **({"kept": True} if give["keep"] else {})}, "Kept the mood"
        else:
            block = next((b for b in blocks if b["id"] == give.get("id")), None)
            _require(block, "No block with that id")
            if verb == "keep":
                _require(set(give) == {"id", "on"} and type(give["on"]) is bool, "Say whether it stays")
                new = {**block, "kept": True} if give["on"] else {k: v for k, v in block.items() if k != "kept"}
                blocks, note = [new if b["id"] == block["id"] else b for b in blocks], "Kept a block"
            elif verb == "move":
                _require(set(give) <= {"id", "before", "size"} and give.get("size", "half") in SIZES, "Give a place or a size")
                new = {**block, **({"size": give["size"]} if "size" in give else {})}
                blocks = _move(blocks, new, give["before"]) if "before" in give else [new if b["id"] == block["id"] else b for b in blocks]
                note = "Moved a block"
            else:
                _require(verb == "remove" and set(give) == {"id"}, "Choose one action")
                blocks, note = [b for b in blocks if b["id"] != block["id"]], "Removed a block"
        if blocks != page["blocks"] or mood != page.get("mood"):
            _save(store, world, page, blocks, "robin", "You", note, mood)
        return view(store.tables, world)
