"""Main Group: the owner writes to projects and to Main from one chat, and each message goes only where it was tagged.

A project's message lands in that project's own conversation. Lines for Main, and the owner's notes, go in Group's own:
anything written in Main's private conversation wakes Main.
"""
from __future__ import annotations

from core.studio_base import Conflict, DESK_FOLDER, ROBIN, ToolError

SEEN = "thread_seen"        # thread -> the last line the owner has seen
SENT = "group_sent"         # entry -> {post, world, re?}: a copy of a line written here, the first copy, what it replies to
KEPT = "group_kept"         # entry -> {world}: an agent's line he saw or replied to here, which stays in the chat
SAID = 30                   # lines of his own the chat shows
TITLE = "Group"
MAX_PROJECTS = 12
LOOKING = "\n\n(Robin was looking at the card of "
REPLYING = "\n\n(Robin is replying to this message of yours: “"
QUOTE = 240
HINT = (" It is Main Group, the chat Robin shares with Main and every PM: answer there in a few lines. A message reaches only "
        "who Robin tagged, and each PM speaks for its own project.")


def thread(studio):
    return studio.store.tables.get("settings", {}).get("group_thread")


def ensure(studio):
    """Group's conversation, made the first time it is needed. What was said before then counts as seen."""
    main, known = studio.main_id(), thread(studio)
    if known is None:
        folder = (studio.store.tables.get("worlds", {}).get("desk") or {}).get("folder") or str(studio.vault / DESK_FOLDER)
        known = studio.book.open("desk", folder, TITLE, [ROBIN] + ([main] if main else []))["id"]
        last = {}
        for entry in studio.store.tables.get("thread_entries", {}).values():
            last[entry["thread"]] = max(entry["seq"], last.get(entry["thread"], 0))
        studio.store.commit({"settings": {"group_thread": known}, SEEN: last})
    elif main and main not in studio.book.thread(known)["participants"]:
        studio.book.join(known, main)
    return known


def seen(studio, body):
    """The owner has read this conversation up to ``seq``."""
    thread_id, seq, shown = body.get("thread"), body.get("seq"), body.get("entry")
    if not isinstance(thread_id, str) or studio.book.thread(thread_id) is None:
        raise ToolError("unknown thread")
    if isinstance(shown, str):
        _keep(studio, shown, thread_id)
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
        raise ToolError("seq is the number of the last line read")
    if seq > studio.store.tables.get(SEEN, {}).get(thread_id, 0):
        studio.store.commit({SEEN: {thread_id: seq}})
    return {"thread": thread_id, "seq": studio.store.tables.get(SEEN, {}).get(thread_id, 0)}


def _keep(studio, entry_id, thread_id=None):
    """A line an agent wrote, seen or replied to in Main Group, stays in the chat."""
    entry = studio.store.tables.get("thread_entries", {}).get(entry_id)
    if entry is None or entry["kind"] != "message" or entry["from"] == ROBIN or thread_id not in (None, entry["thread"]):
        return
    world = (studio.book.thread(entry["thread"]) or {}).get("world") or "desk"
    if entry_id not in studio.store.tables.get(KEPT, {}):
        studio.store.commit({KEPT: {entry_id: {"world": world}}})


def _name(studio, world):
    return (studio.store.tables.get("worlds", {}).get(world) or {}).get("name") or world


def post(studio, body):
    """``{text, projects?, main?, about?, reply?}``. Each project gets its own copy, sent to its lead alone; with nobody tagged
    the line is the owner's note and wakes nobody. ``reply`` is the message he answers: whoever wrote it reads which one.
    Every target is checked before anything is sent."""
    text, projects, about, reply = body.get("text"), body.get("projects") or [], body.get("about"), body.get("reply")
    replied = studio.store.tables.get("thread_entries", {}).get(reply) if isinstance(reply, str) else None
    if reply is not None and (replied is None or replied["from"] == ROBIN):
        raise ToolError("that message is not here any more")
    if not isinstance(text, str) or not text.strip():
        raise ToolError("write something first")
    if not isinstance(projects, list) or len(projects) > MAX_PROJECTS or not all(isinstance(p, str) for p in projects):
        raise ToolError("projects is a list of at most " + str(MAX_PROJECTS) + " project ids")
    worlds, rooms, leads = studio.store.tables.get("worlds", {}), {}, {}
    for world in dict.fromkeys(projects):
        if world == "desk" or not worlds.get(world) or worlds[world].get("closed"):
            raise ToolError("that project is not open")
        lead = studio.project_pm(world)
        if lead is None or lead.get("failed"):
            raise Conflict(_name(studio, world) + (" has no lead yet" if lead is None else "'s lead needs your help first"))
        rooms[world], leads[world] = studio.project_room(world), lead["id"]
    to_main = bool(body.get("main"))
    if to_main:
        main = studio.agents().get(studio.main_id() or "")
        if main is None:
            raise Conflict("Main is not started")
        if main.get("failed"):
            raise Conflict("Main needs your help first")
        if main.get("provider") == "hermes":
            raise Conflict("Main runs on Hermes: write to it in Main's conversation")
    quote = ""
    if replied is not None:
        words = " ".join((studio.book.texts(replied["thread"]).get(reply) or "").split())
        quote = REPLYING + words[:QUOTE] + ("…" if len(words) > QUOTE else "") + "”)"

    def mine(thread):
        return quote if replied is not None and replied["thread"] == thread else ""
    sent = [{"world": world, "entry": studio.robin_post(room, text.rstrip() + mine(room), to=[leads[world]])["id"]}
            for world, room in rooms.items()]
    if to_main or not sent:
        said = text.rstrip() + (mine(ensure(studio)) if to_main else "")
        if to_main and isinstance(about, str) and worlds.get(about) and about != "desk":
            said += LOOKING + _name(studio, about) + ", project id " + about + ".)"
        entry = studio.robin_post(ensure(studio), said, to=[studio.main_id()] if to_main else [])
        sent.append({"world": "desk", "entry": entry["id"], "note": not to_main})
    more = {"re": reply} if replied is not None else {}
    studio.store.commit({SENT: {s["entry"]: {"post": sent[0]["entry"], "world": None if s.get("note") else s["world"], **more}
                                for s in sent}})
    if replied is not None:
        _keep(studio, reply)
    return {"sent": sent}


def said(studio):
    """The owner's last lines here, oldest first: ``{entry, at, to, re}``. ``to`` names the projects it went to, and Main as
    ``desk``; empty, it is his note. ``re`` is the message it replies to, or None."""
    entries, lines = studio.store.tables.get("thread_entries", {}), {}
    for entry, record in studio.store.tables.get(SENT, {}).items():
        first = entries.get(record["post"])
        if first is None:
            continue
        line = lines.setdefault(record["post"], {"entry": record["post"], "at": first["at"], "to": [], "re": record.get("re")})
        if record["world"]:
            line["to"].append(record["world"])
    return sorted(lines.values(), key=lambda line: line["at"])[-SAID:]


def own_words(text):
    """What the owner typed, without the line about the card he was on or the message he replied to."""
    return (text or "").split(LOOKING, 1)[0].split(REPLYING, 1)[0]
