"""What changed in the owner's projects since he last looked at Group, from TAKAMA's own records."""
from __future__ import annotations

import time

from core.studio_base import ROBIN, unix
from work import annotations

VISIT = "group_visit"   # setting: {"from": the look before this one, "at": the last moment he was here}
AWAY = 30 * 60          # seconds; back sooner is the same look
KEEP = 60               # seconds between two saves of "at"
SHOWN = 6
MADE = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".mov", ".webm", ".html", ".pdf")


def visit(studio, here, now=None):
    """When his look before this one ended. ``here``: he is at Group now."""
    now = time.time() if now is None else now
    known = studio.store.tables.get("settings", {}).get(VISIT) or {"from": now, "at": now}
    if here and (now - known["at"] >= KEEP or VISIT not in studio.store.tables.get("settings", {})):
        known = {"from": known["at"] if now - known["at"] >= AWAY else known["from"], "at": now}
        studio.store.commit({"settings": {VISIT: known}})
    return known["from"]


def _main_wrote(studio, world, since):
    """The last thing Main wrote to this project's PM, and the PM's answer."""
    main, pm = studio.main_id(), studio.project_pm(world)
    thread = studio.store.tables.get("pair_threads", {}).get("::".join(sorted((main, pm["id"])))) if main and pm else None
    entries = studio.book.entries(thread) if thread else []
    said = [e for e in entries if e["from"] == main and (unix(e["at"]) or 0) > since]
    if not said:
        return None
    texts = studio.book.texts(thread)
    answer = next((e for e in entries if e["from"] == pm["id"] and e["seq"] > said[-1]["seq"]), None)
    return {"text": texts.get(said[-1]["id"], "")[:1200], "at": said[-1]["at"], "pm": pm["name"],
            "answer": texts.get(answer["id"], "")[:1200] if answer else None}


def changes(host, worlds, here=False, shown=(), now=None):
    """``{at, projects}``: for each project where something happened, what was finished, answered and made, and what Main wrote.
    ``shown``: reports that have a card already."""
    studio = host.studio
    since = visit(studio, here, now)
    notes = {}
    for note in studio.store.tables.get(annotations.TABLE, {}).values():
        last = (note.get("replies") or [None])[-1]
        if note.get("world") and note["status"] != annotations.RESOLVED and last and last["from"] != ROBIN and (unix(last["at"]) or 0) > since:
            notes.setdefault(note["world"], []).append({"id": note["id"], "note": note["text"], "answer": last["text"], "at": last["at"]})
    made = {}
    for entry in studio.store.tables.get("thread_entries", {}).values():
        if entry["kind"] == "report" and entry["id"] not in shown and (unix(entry["at"]) or 0) > since:
            files = made.setdefault((studio.agents().get(entry["from"]) or {}).get("world"), {})
            files.update({r["path"]: entry["at"] for r in entry.get("receipts") or [] if r.get("exists") and r["path"].lower().endswith(MADE)})
    out = []
    for world in worlds:
        ledger = host.keeper._book(world["id"]).get("items") or {}
        done = sorted((i for i in ledger.values() if i["status"] == "done" and (i.get("updated") or 0) > since), key=lambda i: i["updated"], reverse=True)
        answered = sorted(notes.get(world["id"], []), key=lambda n: n["at"], reverse=True)
        files, main = made.get(world["id"], {}), _main_wrote(studio, world["id"], since)
        if done or answered or files or main:
            out.append({"world": world["id"], "name": world["name"], "done": {"count": len(done), "last": [i["text"] for i in done[:SHOWN]]},
                        "answered": {"count": len(answered), "last": answered[:SHOWN]},
                        "made": {"count": len(files), "last": sorted(files, key=files.get, reverse=True)[:SHOWN]}, "main": main})
    return {"at": since, "projects": out}
