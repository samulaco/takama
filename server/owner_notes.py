"""The owner's notes on files and boards: the page's routes, the message an agent gets, and the agent's own tool.

A note waits as a draft until the owner sends them. Each agent gets its notes in one message; a board's go to who leads there.
"""
from __future__ import annotations

import posixpath

from core import messaging
from core import studio_base
from server.owner_api import _group_maker, _name, gone, maker_of, pin_note, plain, reading_lead
from tables import spatial
from work import annotations
from work import viewer as viewer_mod
from work.worlds_base import DESK_WORLD, world_for_path

ACTIONS = ("annotations", "annotate", "annotation_edit", "annotation_delete", "annotation_resolve", "annotation_reply",
           "send_review", "project_notes")
MAX_PLACES = 50     # files and boards in one send
LISTED = 30         # notes the agent's tool lists


def _wrap(call):
    """Say what the notes or the viewer refuse as a ``ToolError``."""
    try:
        return call()
    except (annotations.AnnotationError, viewer_mod.ViewerError) as exc:
        raise studio_base.ToolError(str(exc))


# -- what a note is on -----------------------------------------------------------------------------

def _board_names(tables, world):
    """The names of a project's boards, and of the stages of its conversations."""
    rooms = {world + "/" + thread["id"]: thread.get("title") for thread in tables.get("threads", {}).values()
             if thread.get("world") == world}
    return {**rooms, **{c["id"]: c["name"] for c in spatial._canvases(tables, world)}}


def _target(studio, viewer, path):
    """``{path, kind, hash, world, name, full}`` of a file the owner may see, or of a board."""
    if isinstance(path, str) and path.startswith(annotations.BOARD):
        given = path[len(annotations.BOARD):]
        world = given.split("/", 1)[0]
        tables = studio.store.tables
        if world not in tables.get("worlds", {}):
            raise studio_base.ToolError("no board with that id")
        key = spatial._key(tables, world, given)
        name = _board_names(tables, world).get(key) or "Board"
        return {"path": annotations.BOARD + key, "kind": "board", "hash": "", "world": world, "name": name, "full": None}
    if viewer is None:
        raise studio_base.ToolError("comments need a vault")
    full = _wrap(lambda: viewer.resolve(path))
    rel = viewer.rel(full)
    return {"path": rel, "kind": viewer_mod.kind_of(full.name), "hash": annotations.content_hash(full),
            "world": world_for_path(studio, viewer.vault, rel), "name": full.name, "full": full}


def _plain_text(viewer, target, given=None):
    """The text a file's text comments are placed in: what the page measured, else the file itself."""
    if target["kind"] not in ("markdown", "text"):
        return None
    if isinstance(given, str) and len(given) <= annotations.MAX_PLAIN:
        return given
    return _wrap(lambda: viewer.text(target["path"]))["text"]


def _about_object(studio, target, anchor):
    """A board note's anchor, with the name and the file of the object it is on."""
    node = anchor.get("node")
    if target["kind"] != "board" or not isinstance(node, str):
        return {}
    key, tables = target["path"][len(annotations.BOARD):], studio.store.tables
    found = next((n for n in spatial._board(tables, key, spatial._head(tables, key)) if n["id"] == node), None)
    if found is None:
        return {}
    path = found.get("path")
    name = found.get("title") or (posixpath.basename(path) if path else " ".join(str(found.get("text") or "").split())[:60])
    return {**({"name": name} if name else {}), **({"path": path} if path else {})}


# -- the page's routes -----------------------------------------------------------------------------

def _shown(studio, record):
    """A note as the page shows it, with the names of who has it and who answered."""
    return {**record, "to_names": [_name(studio, a) for a in record.get("to") or []],
            "replies": [{**r, "name": "You" if r["from"] == studio_base.ROBIN else _name(studio, r["from"])}
                        for r in record.get("replies") or []]}


def listing(studio, viewer, path, plain=None):
    """A file's or board's notes in order, each with its place in the current text (``range``) and whether it was made on
    this version (``current``)."""
    target = _target(studio, viewer, path)
    book = annotations.Book(studio.store)
    text = _plain_text(viewer, target, plain)
    places = book.relocate(target["path"], text, target["hash"]) if text is not None else {}
    comments = [_shown(studio, annotations.view(r, places, target["hash"])) for r in book.for_path(target["path"])]
    return {"path": target["path"], "hash": target["hash"], "kinds": list(annotations.kinds_for(target["kind"])),
            "comments": comments, "drafts": sum(1 for c in comments if c["sent"] is None)}


def project(studio, viewer, world):
    """Every note of a project, oldest first, each with the name of what it is on."""
    if world not in studio.store.tables.get("worlds", {}):
        raise studio_base.ToolError("unknown project")
    boards = _board_names(studio.store.tables, world)
    notes = []
    for record in annotations.Book(studio.store).for_world(world):
        path = record["path"]
        board = path[len(annotations.BOARD):] if path.startswith(annotations.BOARD) else None
        notes.append({**_shown(studio, annotations.view(record, {}, record["hash"])), "board": board,
                      "name": boards.get(board) or "Board" if board else posixpath.basename(path)})
    return {"world": world, "notes": notes, "drafts": sum(1 for n in notes if n["sent"] is None)}


def add(studio, viewer, path, anchor, text):
    """A draft on a file or board. ``anchor`` is ``{kind, ...}``, as ``annotations`` describes each kind."""
    target = _target(studio, viewer, path)
    anchor = anchor if isinstance(anchor, dict) else {}
    book = annotations.Book(studio.store)
    record = _wrap(lambda: book.add(target["path"], target["hash"], target["kind"], anchor.get("kind"), anchor, text,
                                    world=target["world"]))
    more = _about_object(studio, target, record["anchor"])
    if more:
        record = {**record, "anchor": {**record["anchor"], **more}}
        studio.store.commit({annotations.TABLE: {record["id"]: record}})
    return {"comment": _shown(studio, record)}


def edit(studio, ann_id, text):
    return {"comment": _shown(studio, _wrap(lambda: annotations.Book(studio.store).edit(ann_id, text)))}


def delete(studio, ann_id):
    return {"deleted": _wrap(lambda: annotations.Book(studio.store).delete(ann_id))["id"]}


def resolve(studio, ann_id, resolved):
    return {"comment": _shown(studio, _wrap(lambda: annotations.Book(studio.store).resolve(ann_id, bool(resolved))))}


# -- sending ---------------------------------------------------------------------------------------

def _to_board(studio, world, text):
    """The owner's words about a board, to who leads there: the project's PM, or Main."""
    room = studio.desk_thread() if world == DESK_WORLD else studio.project_room(world)
    if room is None:
        raise studio_base.ToolError("this project has no room yet; request a lead first")
    reading_lead(studio, world)
    return studio.robin_post(room, text)


def _headline(studio, target):
    if target["kind"] != "board":
        return None
    project = (studio.store.tables["worlds"].get(target["world"]) or {}).get("name") or "Main"
    return "Notes on the board “" + target["name"] + "” of " + project + " (`" + target["path"] + "`)"


def send(studio, vault, viewer, paths, to=None):
    """Send the owner's drafts on these files and boards as one batch, one message for each agent, chosen as in ``pin_note``.
    ``to`` is the person the page showed when no maker is recorded. Every reader is checked before anything is sent."""
    if isinstance(paths, str):
        paths = [paths]
    if not isinstance(paths, list) or not paths or len(paths) > MAX_PLACES or not all(isinstance(p, str) for p in paths):
        raise studio_base.ToolError("name the files to send a review of")
    book, places = annotations.Book(studio.store), []
    for path in dict.fromkeys(paths):
        target = _target(studio, viewer, path)
        drafts = book.drafts(target["path"])
        if drafts:
            places.append((target, drafts))
    if not places:
        raise studio_base.ToolError("there are no comments to send yet")
    if len({target["world"] for target, _ in places}) > 1:
        raise studio_base.ToolError("send one project's files in a review")
    groups = {}
    for target, drafts in places:
        maker = None
        if target["kind"] != "board":
            maker, _ = maker_of(studio, target["path"])
            if not maker and vault is not None:
                maker, _ = _group_maker(studio, vault, target["path"])
        groups.setdefault(maker or "", []).append((target, drafts))
    for maker, members in groups.items():
        if maker and gone(studio, maker):
            reading_lead(studio, members[0][0]["world"], maker)
        elif not maker and (to is None or all(target["kind"] == "board" for target, _ in members)):
            reading_lead(studio, members[0][0]["world"])
    batch, sent, messages = messaging.new_id("rev"), [], []
    for maker, members in groups.items():
        sections = []
        for target, drafts in members:
            text = _plain_text(viewer, target)
            if text is not None:
                book.relocate(target["path"], "\n".join(plain(line) for line in text.splitlines()), target["hash"])
            lost = {d["id"] for d in drafts if book.get(d["id"])["lost"]}
            sections.append(annotations.review_message(target["path"], drafts, lost_ids=lost, title=_headline(studio, target)))
        body = "\n\n".join(sections) + "\n\nWhen one is done, say what you changed with answer_note."
        if len(body) > annotations.MAX_MESSAGE:
            raise studio_base.ToolError("that is too much for one message; send fewer files or comments at a time")
        lead = next((m for m in members if m[0]["kind"] != "board"), None)
        if lead is None:
            entry = _to_board(studio, members[0][0]["world"], body)
        else:
            entry = pin_note(studio, vault, lead[0]["path"], body, annotations.first_anchor(lead[1][0]), to=None if maker else to)
        ids, recipients = [d["id"] for _, drafts in members for d in drafts], list(entry.get("to") or [])
        book.mark_sent(ids, batch, to=recipients, thread=entry.get("thread"))
        sent += ids
        messages.append({"entry": entry.get("id"), "thread": entry.get("thread"), "to": recipients,
                         "to_names": [_name(studio, a) for a in recipients], "paths": [t["path"] for t, _ in members],
                         "count": len(ids)})
    everyone = list(dict.fromkeys(a for m in messages for a in m["to"]))
    return {"batch": batch, "count": len(sent), "to": everyone, "to_names": [_name(studio, a) for a in everyone],
            "messages": messages}


def reply(studio, vault, ann_id, text):
    """The owner answers on a note that was sent. It goes at once to whoever has the note, which opens it again; when they
    are ``gone``, to whoever a new note there would reach, who has the note from then on."""
    book = annotations.Book(studio.store)
    record = _wrap(lambda: book.get(ann_id))
    if record["sent"] is None:
        raise studio_base.ToolError("send the note first")
    text = _wrap(lambda: annotations._comment(text))
    short = " ".join(record["text"].split())
    said = ("About note " + str(record["n"]) + " on `" + record["path"] + "` (“" + short[:120] + ("…" if len(short) > 120 else "")
            + "”): " + text)
    still = [a for a in record.get("to") or [] if not gone(studio, a)]
    if still and record.get("thread"):
        studio.robin_post(record["thread"], said, to=still)
    else:
        entry = (_to_board(studio, record["world"], said) if record["path"].startswith(annotations.BOARD)
                 else pin_note(studio, vault, record["path"], said, {}))
        readers = [a for a in entry.get("to") or [] if a != studio_base.ROBIN]
        if readers:
            book.hand_to(ann_id, readers, entry.get("thread"))
    return {"comment": _shown(studio, _wrap(lambda: book.reply(ann_id, studio_base.ROBIN, text)))}


def action(studio, vault, viewer, name, body):
    """Run one of ``ACTIONS``."""
    if name == "project_notes":
        return project(studio, viewer, body.get("world"))
    if name == "annotations":
        return listing(studio, viewer, body.get("path"), body.get("text"))
    if name == "annotate":
        return add(studio, viewer, body.get("path"), body.get("anchor"), body.get("text"))
    if name == "annotation_edit":
        return edit(studio, body.get("id"), body.get("text"))
    if name == "annotation_delete":
        return delete(studio, body.get("id"))
    if name == "annotation_resolve":
        return resolve(studio, body.get("id"), body.get("resolved", True))
    if name == "annotation_reply":
        return reply(studio, vault, body.get("id"), body.get("text"))
    if name == "send_review":
        return send(studio, vault, viewer, body.get("paths") or body.get("path"), to=body.get("to"))
    raise studio_base.ToolError("unknown comment action")


# -- the agent's tool ------------------------------------------------------------------------------

def tool(studio, agent_id, args):
    """``answer_note``: list the notes that wait in the agent's project, or say what was done about one. Only the owner
    closes a note."""
    seat = studio.agent(agent_id)
    world = DESK_WORLD if seat["role"] == "main" else seat.get("world")
    book = annotations.Book(studio.store)

    def mine(record):
        return record["sent"] is not None and (agent_id in (record.get("to") or []) or record.get("world") == world)

    if not args:
        waiting = [r for r in book.all().values() if r["status"] == annotations.SENT and mine(r)]
        waiting.sort(key=lambda r: (agent_id not in (r.get("to") or []), r["sent"], r["n"]))
        return {"waiting": len(waiting), "notes": [
            {"on": r["path"], "n": r["n"], "where": annotations.describe(r, lost=bool(r.get("lost"))), "text": r["text"],
             "to_you": agent_id in (r.get("to") or []),
             **({"answers": [{"by": _name(studio, a["from"]), "text": a["text"]} for a in r["replies"]]} if r.get("replies") else {})}
            for r in waiting[:LISTED]]}
    on, number = args.get("on"), args.get("n")
    if not isinstance(on, str) or isinstance(number, bool) or not isinstance(number, int):
        raise studio_base.ToolError("name the note: on (the file or board as Robin's message writes it) and n (its number)")
    record = _wrap(lambda: book.numbered(on.strip(), number))
    if not mine(record):
        raise studio_base.ToolError("that note is not in your project")
    file = studio._attachments([{"path": args["file"]}])[0]["path"] if args.get("file") else None
    record = _wrap(lambda: book.reply(record["id"], agent_id, args.get("text"), file))
    name = "the board" if on.startswith(annotations.BOARD) else posixpath.basename(on)
    studio.note(seat["name"] + " answered note " + str(number) + " on " + name, agent=agent_id, world=seat.get("world"))
    return {"on": record["path"], "n": record["n"], "status": record["status"]}
