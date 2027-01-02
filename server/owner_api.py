"""What the owner's page asks for, built from the studio: state, reports, rooms, projects, files and comments.

No HTTP here: the host calls these and turns the results into JSON (``OWNER_API.md``).
"""
from __future__ import annotations

import hashlib
import json
import posixpath
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from core.paths import ROOT
from work import annotations
from work import designos
from agents import attach
from agents import hermes_main
from agents import resident_home
from work import kibun_look
from work import koma_kit
from tables import spatial
from core import studio_base
from studio import launch as launch_mod
from work import takes as takes_mod
from work import viewer as viewer_mod
from work import worlds as worlds_mod
from work.worlds_base import DESK_WORLD, list_projects, PLANETS, PROJECT_NAME_RE, world_for_path

VERSION = 3
ACTIVITY_WINDOW = 40
HANDOFF_MAX = 200
TITLE_MAX = 140
REPORT_PAGE = 50  # reports in one page
REPORT_PAGE_MAX = 200
_TITLE_MARKS = re.compile(r"^\s*(?:#{1,6}\s+|>\s*|[-*+•]\s+|\d{1,3}[.)]\s+)+")
_INLINE_MARKS = re.compile(r"(\*\*|__|~~|`|==)")


# -- the page's state ------------------------------------------------------------------------------


def state(studio, *, attached=frozenset(), now=None, charter=None, waking=None, asleep=None):
    """The snapshot the page renders from. ``live`` needs the host's ``charter``. ``asleep`` (agent -> bool) says whether
    a waiting agent has no process; without it none is called asleep."""
    now = now or datetime.now(timezone.utc)
    recent = _recent_posts(studio)
    activity = list(studio.store.tables.get("activity", {}).values())
    did = {line.get("agent"): line["text"][:120] for line in activity}
    agents_out = [_agent_view(agent, attached, studio, recent, did, asleep) for agent in list(studio.agents().values())]
    agents_by_id = {a["id"]: a for a in agents_out}
    reports = _report_items(studio, agents_by_id)
    needs = _needs(studio, agents_by_id, reports)
    worlds_out = [_world_view(world_id, record, agents_out, needs)
                 for world_id, record in studio.store.tables.get("worlds", {}).items()
                 if world_id != DESK_WORLD and not record.get("closed")]
    for world in worlds_out:
        due = _cleanup(studio, world["folder"])
        world["cleanup"] = {"since": due["since"], "after": due["after"]} if due else None
    return {
        "version": VERSION,
        "now": now.isoformat(),
        "desk": studio.desk_thread(),
        "desk_last": desk_last(studio),
        "main": studio.main_id(),
        "worlds": worlds_out,
        "agents": agents_out,
        "needs": needs,
        "reports": reports[:REPORT_PAGE],
        "reports_unread": sum(1 for r in reports if r["status"] == "unread"),
        "rooms": rooms_list(studio),
        "activity": activity[-ACTIVITY_WINDOW:],
        "vault": vault_view(studio.vault),
        "file_ops": worlds_mod.recent_ops(studio),
        "notes": annotations.counts(studio.store),
        **({"live": _live_view(charter.usage(studio, waking=waking), agents_out, asleep)} if charter is not None else {}),
    }


def _live_view(live, agents_out, asleep):
    """The charter's count plus ``awake``: how many agents have a process now, in all and per project."""
    if asleep is None:
        return live
    awake = [a["world"] or "desk" for a in agents_out
             if a["state"] not in ("resting", "failed", "retired") and not a["asleep"]]
    return {**live, "awake": len(awake),
            "per_world": {w: {**entry, "awake": awake.count(w)} for w, entry in live["per_world"].items()}}


def vault_view(vault):
    """The vault's name and its top-level folder names, so the page can open the paths agents write."""
    if vault is None:
        return None
    try:
        roots = sorted(p.name for p in Path(vault).iterdir() if p.is_dir() and not p.name.startswith("."))
    except OSError:
        roots = []
    return {"name": Path(vault).name, "roots": roots}


# -- reports ---------------------------------------------------------------------------------------


def mark_report_read(studio, body):
    """Mark a report read by the owner."""
    return studio.robin_read_report(_entry_arg(body, "mark read"), earlier=(body or {}).get("earlier") is True)


def _entry_arg(body, what):
    entry = (body or {}).get("entry")
    if not isinstance(entry, str) or not entry:
        raise studio_base.ToolError("name the report to " + what)
    return entry


def answer_report(studio, body):
    """The owner answers a report. Returns ``{entry, status, answer}``."""
    entry = _entry_arg(body, "answer")
    answer = studio.robin_answer_report(entry, (body or {}).get("text"))
    return {"entry": entry, "status": studio.report_status(entry), "answer": answer["id"]}


def dismiss_report(studio, body):
    """Close a report's need unanswered. Returns ``{entry, status}``."""
    return studio.robin_dismiss_report(_entry_arg(body, "dismiss"))


def plain_title(text):
    """A report's first line without its Markdown marks, skipping lines that are only marks or a fold-away tag."""
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line or re.fullmatch(r"</?details[^>]*>|</?summary>|[-*_=]{3,}|```.*|~~~.*|\|?[\s:|-]+\|?", line):
            continue
        summary = re.fullmatch(r"<details[^>]*>\s*<summary>(.*?)</summary>", line)
        line = plain(summary.group(1) if summary else line)
        if line:
            return line[:TITLE_MAX]
    return ""


def plain(line):
    """One line with its Markdown marks taken off."""
    line = _INLINE_MARKS.sub("", _TITLE_MARKS.sub("", line))
    line = re.sub(r"(?<![\w*])\*(\S[^*]*?)\*(?![\w*])", r"\1", line)
    return re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line).strip()


def _report_items(studio, agents_by_id=None, *, with_text=False):
    """Every report to the owner and to Main, newest first, with its ``studio.report_status``."""
    agents_by_id = agents_by_id if agents_by_id is not None else studio.agents()
    out = []
    readers = {studio_base.ROBIN, studio.main_id()}
    for entry in studio.book.of_kind("report"):
        if readers.isdisjoint(entry.get("to") or []):
            continue
        text = _entry_text(studio, entry).strip()
        agent = agents_by_id.get(entry["from"]) or {}
        thread = studio.book.thread(entry["thread"]) or {}
        item = {"entry": entry["id"], "thread": entry["thread"], "agent": entry["from"],
                "agent_name": agent.get("name") or _name(studio, entry["from"]),
                "world": agent.get("world") or thread.get("world"), "to": list(entry.get("to") or []),
                "title": plain_title(text), "at": entry.get("at"), "status": studio.report_status(entry["id"]),
                "needs": studio.report_need(entry["id"])}
        if with_text:
            item["text"] = text
            item["receipts"] = entry.get("receipts") or []
        out.append(item)
    out.sort(key=lambda r: (r["at"] or "", r["entry"]), reverse=True)
    return out


def reports_page(studio, *, world=None, before=None, limit=REPORT_PAGE):
    """One page of reports with their text, newest first: a project's, Main's own (``"desk"``) or all of them.
    ``before`` is the last entry id of the previous page."""
    if world is not None and not isinstance(world, str):
        raise studio_base.ToolError("world must be a project id")
    try:
        limit = max(1, min(REPORT_PAGE_MAX, int(limit)))
    except (TypeError, ValueError):
        raise studio_base.ToolError("limit must be a number")
    items = _report_items(studio, with_text=True)
    if world == DESK_WORLD:
        items = [r for r in items if r["world"] in (None, DESK_WORLD)]
    elif world is not None:
        items = [r for r in items if r["world"] == world]
    unread = sum(1 for r in items if r["status"] == "unread")
    if before is not None:
        at = next((i for i, r in enumerate(items) if r["entry"] == before), None)
        if at is None:
            raise studio_base.ToolError("unknown report")
        items = items[at + 1:]
    return {"reports": items[:limit], "more": len(items) > limit, "unread": unread}


# -- rooms and threads -----------------------------------------------------------------------------

LAST_TEXT_MAX = 140


def _entry_text(studio, entry):
    text = entry.get("text")
    return studio.book.texts(entry["thread"]).get(entry["id"], "") if text is None else text


def _latest(studio, thread_id):
    """A thread's newest entry, the last line a person or an agent said in it, and how many lines were for the owner."""
    entries = studio.book.entries(thread_id)
    last = entries[-1] if entries else {"seq": 0, "at": None, "from": None}
    said = next((e for e in reversed(entries) if e["from"] != studio_base.HOST_SENDER), None)
    return {"incoming_count": sum(e["from"] not in (studio_base.ROBIN, studio_base.HOST_SENDER)
                                  and (not e.get("to") or studio_base.ROBIN in e["to"]) for e in entries),
            "last_seq": last["seq"], "last_at": last["at"], "last_from": last["from"],
            "last_by": said["from"] if said else None,
            "last_text": plain_title(_entry_text(studio, said))[:LAST_TEXT_MAX] if said else ""}


def desk_last(studio):
    """The newest entry of Main's thread, or None when it has none."""
    thread = studio.desk_thread()
    latest = _latest(studio, thread) if thread else None
    return latest if latest and latest["last_from"] else None


def rooms_list(studio, world=None):
    """Every room, or one project's, with what the sidebar needs: kind, lead, members, pause, last message."""
    project_rooms = set(studio.store.tables.get("project_rooms", {}).values())
    out = []
    for record in studio.rooms():
        if world not in (None, record["world"]):
            continue
        latest = _latest(studio, record["id"])
        out.append({"id": record["id"], "world": record["world"], "title": record["title"], "kind": record["room"],
                    "lead": record.get("lead"), "members": [p for p in record["participants"] if p != studio_base.ROBIN],
                    "paused": bool(record.get("paused")),
                    "project": record["id"] in project_rooms,
                    **latest, "last_at": latest["last_at"] or record.get("created_at")})
    kind_order = {"project": 0, "work": 1, "direct": 2}
    out.sort(key=lambda r: (kind_order.get(r["kind"], 3), r["title"].lower()))
    return out


def thread_view(studio, thread_id, since=None):
    """One thread's entries, with their status and names. ``reader=None``: the owner reads any thread without joining it."""
    record = studio.book.thread(thread_id)
    if record is None:
        raise studio_base.ToolError("unknown thread")
    entries = studio.book.read(thread_id, since=since, reader=None)
    out = []
    for entry in entries:
        item = dict(entry)
        item["from_name"] = "Robin" if entry["from"] == studio_base.ROBIN else entry.get("from_name", entry["from"])
        if entry["from"] == studio_base.ROBIN:
            item["delivery"] = _delivery(studio, entry)
        status = _entry_status(studio, entry)
        if status is not None:
            item["status"] = status
        if entry["kind"] == "report":
            item["needs_open"] = studio.report_need(entry["id"]) is not None
        if entry.get("option_takes"):
            picks = [studio.takes.get(ids[0]) if ids else None for ids in entry["option_takes"]]
            item["option_picks"] = [{"label": t["label"], "path": t.get("shared") or t["path"]} if t else None for t in picks]
        out.append(item)
    view = {"thread": {"id": record["id"], "title": record["title"], "world": record["world"],
                       "participants": record["participants"], "path": record["path"]},
            "entries": out}
    if record.get("room"):
        view["thread"]["room"] = {"kind": record["room"], "lead": record.get("lead"), "paused": bool(record.get("paused")),
                                  "budget": room_budget(studio, record)}
        view["side"] = side_lines(studio, record)
    return view


def _delivery(studio, entry):
    """How far the owner's message has got with each recipient: read, delivered, queued or enqueued."""
    receipts = studio.store.tables.get("receipts", {})
    out = {}
    for recipient in entry.get("to") or []:
        fact = receipts.get(entry["id"] + ":" + recipient) or {}
        state = next((name for name in ("read", "delivered", "queued", "enqueued") if fact.get(name)), None)
        if state:
            out[recipient] = state
    return out


SIDE_MAX = 60


def side_lines(studio, room):
    """What agents said to each other in their own threads, in the room's project, since the room opened."""
    members = set(room["participants"]) - {studio_base.ROBIN}
    out = []
    for record in studio.book.threads_in(room["world"]):
        if record["id"] == room["id"] or record.get("room"):
            continue
        picked = [e for e in studio.book.entries(record["id"])
                  if e["from"] != studio_base.ROBIN and studio_base.ROBIN not in (e.get("to") or [])
                  and (e["from"] in members or members & set(e.get("to") or []))
                  and (e.get("at") or "") >= (room.get("created_at") or "")]
        for e in picked:
            out.append({"id": "side_" + e["id"], "entry": e["id"], "thread": record["id"], "thread_title": record["title"],
                        "kind": e["kind"], "from": e["from"], "from_name": _name(studio, e["from"]),
                        "to_names": [_name(studio, r) for r in e.get("to") or []],
                        "title": _first_line(_entry_text(studio, e)), "at": e.get("at")})
    out.sort(key=lambda s: s["at"] or "")
    return out[-SIDE_MAX:]


def room_budget(studio, room):
    """How many more automatic turns the room's busiest member has in the current window, and who."""
    receipts = getattr(studio.deliverer, "receipts", None)
    limits = getattr(receipts, "limits", None)
    if limits is None:
        return None
    now = receipts.clock() if callable(getattr(receipts, "clock", None)) else time.time()
    table = studio.store.tables.get("agent_turns", {})
    members = [p for p in room["participants"] if p != studio_base.ROBIN]
    left = [(max(0, limits.agent_turns - len([s for s in table.get(m, []) if now - s < limits.agent_window])), m)
            for m in members]
    lowest = min(left) if left else None
    return {"turns_left": lowest[0] if lowest else limits.agent_turns,
            "window_minutes": int(limits.agent_window // 60), "per_agent": limits.agent_turns,
            "lowest": {"agent": lowest[1], "name": _name(studio, lowest[1]), "turns_left": lowest[0]} if lowest else None}


def threads_list(studio, world=None):
    """A world's threads, newest first."""
    records = studio.book.threads_in(world) if world else list(studio.store.tables.get("threads", {}).values())
    out = []
    for record in records:
        entries = studio.book.entries(record["id"])
        last_at = entries[-1]["at"] if entries else record.get("created_at")
        open_items = [{"entry": e["id"], "kind": e["kind"], "from": e["from"],
                       "from_name": _name(studio, e["from"]), "for_robin": studio_base.ROBIN in (e.get("to") or []),
                       "to_names": [_name(studio, r) for r in (e.get("to") or [])],
                       "title": _first_line(_entry_text(studio, e)), "at": e.get("at")}
                      for e in _open_items(studio, entries)]
        out.append({"id": record["id"], "title": record["title"], "world": record["world"],
                    "participants": record["participants"], "entries": len(entries), "last_at": last_at,
                    "open": open_items, "room": record.get("room")})
    out.sort(key=lambda t: t["last_at"] or "", reverse=True)
    return {"threads": out}


def _first_line(text):
    return (text.strip().splitlines() or [""])[0][:TITLE_MAX]


def _name(studio, agent_id):
    if agent_id == studio_base.ROBIN:
        return "Robin"
    return (studio.agents().get(agent_id) or {}).get("name", agent_id)


# -- opening and creating projects -----------------------------------------------------------------


def add_world(studio, vault, folder):
    """The owner opens a project, or a sub-project inside one (nested under its parent), as a world."""
    listing = list_projects(studio, vault)["projects"]
    match = next((p for p in listing if p["folder"] == folder), None)
    if match is None:
        raise studio_base.ToolError("unknown project folder: " + str(folder))
    if match["world"] is not None:
        raise studio_base.Conflict("that folder is already a world")
    world_id, _ = worlds_mod.open_project(studio, vault, folder, by="Robin")
    record = studio.store.tables["worlds"][world_id]
    return _world_view(world_id, record, [], [])


ABOUT_MAX = 300
_FALLBACK_TEMPLATE = """---
type: project
created: {{date}}
updated: {{date}}
summary:
status: Active
priority: Medium
tags:
  - project
hubs:
  - "[[Projects/Projects Hub]]"
---

# {{title}}

## What It Is

## Current State

## Next Action

## History

| Date | Update |
|------|--------|
| YYYY-MM-DD | Project created |
"""


def _project_note(vault, name, about, today):
    """The new project's canonical note, from the vault's own project template when it has one."""
    template = Path(vault) / "Templates" / "Project.md"
    try:
        text = template.read_text(encoding="utf-8")
    except OSError:
        text = _FALLBACK_TEMPLATE
    text = text.replace("{{date}}", today).replace("{{title}}", name)
    about = " ".join(about.split()) if about else ""
    if about:
        text = re.sub(r"^summary:.*$", "summary: " + about, text, count=1, flags=re.M)
        text = re.sub(r"(## What It Is\n\n)(\*[^\n]*\*\n)?", lambda m: m.group(1) + about + "\n", text, count=1)
    text = text.replace("| YYYY-MM-DD | Project created |", "| " + today + " | Project created in TAKAMA |")
    return text


TEMPLATES_FILE = ROOT / "project_templates.json"


def templates(path=None):
    """The creative starting points for a new project (``project_templates.json``)."""
    data = json.loads(Path(path or TEMPLATES_FILE).read_text(encoding="utf-8"))
    return {"templates": data["templates"]}


def template(template_id, path=None):
    found = next((t for t in templates(path)["templates"] if t["id"] == template_id), None)
    if found is None:
        raise studio_base.ToolError("unknown template: " + str(template_id))
    return found


def _studio_section(chosen):
    """The note's record of what the template set up."""
    lines = ["## Studio", "", "Started from the TAKAMA template **" + chosen["label"] + "**.", ""]
    if chosen["folders"]:
        lines.append("- **Folders:** " + ", ".join("`" + f + "`" for f in chosen["folders"])
                     + " (made when something goes in them)")
    if chosen["crew"]:
        lines.append("- **Crew the lead can propose:** " + "; ".join(c["name"] + " (" + c["does"] + ")"
                                                                    for c in chosen["crew"]))
    if chosen["recipe"]:
        lines.append("- **Recipe:** " + " → ".join(chosen["recipe"]))
    lines.append("- **References** dropped in TAKAMA are filed in `Input/References/<date>/` (pictures, video, "
                 "pages, design files) or `Input/Sources/<date>/` (papers and text), each with a `References.md`. "
                 "Set `references-folder:` or `sources-folder:` in this note's frontmatter to choose other folders.")
    return "\n".join(lines) + "\n\n"


def lead_task(project_name, about, chosen):
    """The brief a project's lead starts with, from the template the owner chose."""
    task = "Lead the project " + project_name + ". "
    task += ("Brief: " + about + " " if about else "The brief is in the project note's What It Is. ")
    if chosen and chosen["recipe"]:
        task += "Work through the recipe: " + " → ".join(chosen["recipe"]) + ". "
    if chosen and chosen["crew"]:
        task += ("When a step needs crew, propose them with propose_agent; Robin approves each. Suggested crew: "
                 + "; ".join(c["name"] + " (" + c["does"] + ")" for c in chosen["crew"]) + ". ")
    task += ("Talk with Robin in the project room. For a step with several crew members, open a work room with "
             "open_room and address them there with @name. Report each finished step with report, listing its files.")
    return task


def create_project(studio, vault, name, about=None, *, today=None, template_id=None):
    """Make ``Projects/<name>/<name>.md`` from the project template, then open it as a world. An existing folder, in any
    letter case, is refused. The Projects Hub link stays the owner's to add."""
    chosen = template(template_id) if template_id not in (None, "") else None
    if not isinstance(name, str):
        raise studio_base.ToolError("a project needs a name")
    name = " ".join(name.split())
    if not PROJECT_NAME_RE.match(name) or name.endswith(".") or name.lower() in ("inbox", "projects"):
        raise studio_base.ToolError("a project name is 1-60 letters, digits, spaces or . _ ' & ( ) + -, "
                                   "starting with a letter or digit")
    if about is not None and (not isinstance(about, str) or len(about) > ABOUT_MAX):
        raise studio_base.ToolError("the description is at most " + str(ABOUT_MAX) + " characters")
    projects = Path(vault) / "Projects"
    projects.mkdir(exist_ok=True)
    taken = {entry.name.lower() for entry in projects.iterdir()}
    if name.lower() in taken:
        raise studio_base.Conflict("a project called " + name + " already exists; open it instead")
    folder = projects / name
    folder.mkdir()
    today = today or datetime.now().strftime("%Y-%m-%d")
    note = folder / (name + ".md")
    text = _project_note(vault, name, about, today)
    if chosen is not None and chosen["id"] != "blank":
        text = text.replace("\ntags:\n", "\ntakama-template: " + chosen["id"] + "\ntags:\n", 1)
        section = _studio_section(chosen)
        text = text.replace("## Current State", section + "## Current State", 1) if "## Current State" in text \
            else text.rstrip("\n") + "\n\n" + section
    with open(note, "x", encoding="utf-8") as handle:
        handle.write(text)
    world = add_world(studio, vault, "Projects/" + name)
    if chosen is not None:
        studio.store.commit({"worlds": {world["id"]: {**studio.store.tables["worlds"][world["id"]],
                                                      "template": chosen["id"]}}})
        world["template"] = chosen["id"]
    return world


# -- a project's own page --------------------------------------------------------------------------

BRIEF_MAX = 700


def project_view(studio, viewer, refs, world_id, *, workers=None):
    """What a project page leads with: brief, references, latest takes, rooms and reports, and its workers from
    ``workers.Supervisor``."""
    record = studio.store.tables.get("worlds", {}).get(world_id)
    if record is None or world_id == DESK_WORLD:
        raise studio_base.ToolError("unknown project")
    folder = Path(record["folder"])
    rel = viewer.rel(folder) if viewer is not None else None
    note = folder / (folder.name + ".md")
    meta, brief = _note_brief(note)
    chosen_id = record.get("template") or meta.get("takama-template")
    try:
        chosen = template(chosen_id) if chosen_id else None
    except (studio_base.ToolError, OSError, ValueError):
        chosen = None
    references = refs.recent(world_id, 12) if refs is not None else []
    if not references and viewer is not None and rel is not None:
        references = viewer.recent(rel + "/Input/References", limit=12, kinds={"image", "video", "pdf", "html"})
    takes = _latest_takes(studio, viewer, world_id, rel)
    return {"world": world_id, "name": record.get("name") or world_id, "folder": rel,
            "note": viewer.rel(note) if viewer is not None and note.is_file() else None,
            "brief": brief, "summary": meta.get("summary") or "",
            "template": chosen, "references": references, "takes": takes, "look": kibun_look.current(folder),
            "rooms": rooms_list(studio, world_id),
            "project_room": studio.project_room(world_id),
            "workers": workers.view(world_id) if workers is not None else [],
            "reports": reports_page(studio, world=world_id)}


def project_wall(studio, viewer, world_id, limit=60):
    """Everything in a project the owner can review, newest first. ``source``: ``reference`` (given to it), ``generated``
    (an agent made it) or ``file``."""
    record = studio.store.tables.get("worlds", {}).get(world_id)
    if record is None or world_id == DESK_WORLD:
        raise studio_base.ToolError("unknown project")
    if viewer is None:
        return {"world": world_id, "items": [], "total": 0, "partial": False}
    rel = viewer.rel(Path(record["folder"]))
    found = viewer.reviewable(rel, limit=limit)
    makers = {}
    for entry in sorted(studio.book.of_kind("report"), key=lambda e: e["at"]):
        for receipt in entry.get("receipts") or []:
            makers[receipt.get("path")] = entry["from"]
    for item in found["items"]:
        folders = item["path"][len(rel):].strip("/").lower().split("/")[:-1]
        take = studio.takes.for_path(item["path"]) if getattr(studio, "takes", None) else None
        maker = take["maker"] if take else makers.get(item["path"])
        item["by"] = _name(studio, maker) if maker else None
        item["take"] = {"label": take["label"], "status": take["status"]} if take else None
        item["source"] = ("reference" if "references" in folders or folders[:1] == ["input"]
                          else "generated" if maker or folders[:1] in (["takes"], ["exploration"]) else "file")
    return {"world": world_id, **found}


def _note_brief(note):
    """A project note's frontmatter, and its What It Is as one paragraph."""
    try:
        text = Path(note).read_text(encoding="utf-8")
    except OSError:
        return {}, ""
    meta = {}
    if text.startswith("---\n"):
        block, _, text = text[4:].partition("\n---")
        for line in block.splitlines():
            match = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
            if match:
                meta[match.group(1)] = match.group(2).strip().strip('"')
    section = re.search(r"^## What It Is\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    body = section.group(1) if section else ""
    paragraphs = [" ".join(p.split()) for p in re.split(r"\n\s*\n", body) if p.strip()
                  and not p.strip().startswith(("|", "#", "<!--"))]
    brief = " ".join(paragraphs)
    return meta, (brief[:BRIEF_MAX].rstrip() + "…") if len(brief) > BRIEF_MAX else brief


def _latest_takes(studio, viewer, world_id, rel, limit=8):
    """The project's newest takes: files agents reported and the newest under WIP/, one per take with its versions
    counted."""
    seen, found = set(), []
    agents = studio.agents()
    reports = [e for e in studio.book.of_kind("report")
               if e.get("receipts") and (agents.get(e["from"]) or {}).get("world") == world_id]
    for entry in sorted(reports, key=lambda e: e["at"], reverse=True):
        for receipt in entry["receipts"]:
            if receipt.get("exists") and receipt["path"] not in seen:
                seen.add(receipt["path"])
                found.append({"path": receipt["path"], "by": _name(studio, entry["from"]),
                              "entry": entry["id"], "thread": entry["thread"]})
    if viewer is not None and rel is not None:
        for item in viewer.recent(rel + "/WIP", limit=limit * 4):
            if item["path"] not in seen:
                seen.add(item["path"])
                found.append({"path": item["path"], "by": None})
    groups = {}
    # one group per take, before the limit
    for item in found:
        try:
            group = viewer.take_group(item["path"]) if viewer is not None else None
        except (viewer_mod.ViewerError, OSError):
            continue
        key = group["group"] if group else item["path"]
        if key in groups:
            groups[key]["by"] = groups[key]["by"] or item["by"]
            continue
        groups[key] = {**item, "group": key, "versions": group["versions"] if group else [item["path"]]}
    out = []
    for g in groups.values():
        newest = g["versions"][-1]
        info = viewer.info(newest) if viewer is not None else {}
        by = g["by"] if newest == g["path"] else (_reporter(studio, newest) or g["by"])
        record = studio.takes.for_path(newest) if getattr(studio, "takes", None) else None
        out.append({"path": newest, "name": posixpath.basename(newest), "kind": viewer_mod.kind_of(newest),
                    "take": {"label": record["label"], "status": record["status"], "parents": len(record["parents"])}
                    if record else None,
                    "modified": info.get("modified"), "by": by, "versions": len(g["versions"]), "group": g["group"],
                    "entry": g.get("entry") if newest == g["path"] else None,
                    "thread": g.get("thread") if newest == g["path"] else None})
    out.sort(key=lambda t: t["modified"] or "", reverse=True)
    return out[:limit]


def _reporter(studio, path):
    maker, _ = maker_of(studio, path)
    return _name(studio, maker) if maker else None


# -- who made a file, and notes to them ------------------------------------------------------------


def maker_of(studio, path):
    """The agent whose newest report listed this file, and that report's thread. A worker's report comes first: a PM may
    only pass the file on."""
    agents, best = studio.agents(), None
    for entry in studio.book.of_kind("report"):
        if any(r.get("path") == path for r in entry.get("receipts") or []):
            rank = ((agents.get(entry["from"]) or {}).get("role") == "worker", entry["at"])
            if best is None or rank > best_rank:
                best, best_rank = entry, rank
    return (best["from"], best["thread"]) if best else (None, None)


def _group_maker(studio, vault, path):
    """Who made the take's other versions, newest first, for a version nobody reported."""
    try:
        versions = viewer_mod.Viewer(vault).take_group(path)["versions"]
    except Exception:
        return None, None
    for version in reversed(versions):
        if version != path:
            maker, thread = maker_of(studio, version)
            if maker:
                return maker, thread
    return None, None


def file_context(studio, vault, path):
    """Who made a file, or else the take's other versions; which project it is in; and its take."""
    maker, thread = maker_of(studio, path)
    earlier = False
    if not maker and vault is not None:
        maker, thread = _group_maker(studio, vault, path)
        earlier = bool(maker)
    take = studio.takes.for_path(path) if getattr(studio, "takes", None) else None
    return {"maker": {"agent": maker, "name": _name(studio, maker), "thread": thread, "earlier_version": earlier}
            if maker else None,
            "world": world_for_path(studio, vault, path),
            "take": takes_mod.view(studio.takes, take) if take else None}


def gone(studio, agent_id):
    """Whether this agent will not read what it is sent: it is not here, its project was closed, or an error stopped it."""
    agent = studio.agents().get(agent_id)
    return agent is None or bool(agent.get("retired") or agent.get("failed"))


def reading_lead(studio, world, maker=None):
    """Who leads there, the project's PM or Main, when a note can go to them: one with no maker, or whose ``maker`` is
    ``gone``. Refused when an error stopped the lead, and when a gone maker's note has no lead to take it."""
    lead = studio.agents().get(studio.main_id() or "") if world == DESK_WORLD else studio.project_pm(world) if world else None
    stopped = lead is not None and lead.get("failed")
    if maker and (lead is None or stopped or studio.project_room(world) is None):
        raise studio_base.Conflict(_name(studio, maker) + " made this file and has stopped, and the project has no lead to "
                                   "take the note. Start its lead first; the note is kept")
    if stopped:
        raise studio_base.Conflict(lead["name"] + " stopped after an error. Start it again first; the note is kept")
    return lead


def pin_note(studio, vault, path, text, about, to=None):
    """The owner's note on a file goes to whoever made it. ``to`` names someone else in the file's project when no maker
    is recorded: they get it in the project room, and join it first if needed. When the maker is ``gone`` the project's
    lead gets it, told whose file it is. Nothing is sent to someone who cannot read it (``reading_lead``)."""
    if not isinstance(text, str) or not text.strip():
        raise studio_base.ToolError("write the note first")
    about = {**(about or {}), "path": path}
    maker, report_thread = maker_of(studio, path)
    world = world_for_path(studio, vault, path)
    room = studio.project_room(world) if world else None
    room_record = studio.book.thread(room) if room else None
    if maker and gone(studio, maker) and (to is None or to == maker):
        lead = reading_lead(studio, world, maker)
        if lead["id"] not in room_record["participants"]:
            studio.book.join(room, lead["id"])
        text = text.rstrip() + "\n\n(" + _name(studio, maker) + " made this file and has stopped, so this comes to you.)"
        return studio.robin_post(room, text, to=[lead["id"]], about=about)
    if to is not None and to != maker:
        agent = studio.agent(to)
        if world is None or agent["world"] != world:
            raise studio_base.ToolError(agent["name"] + " is not in this file's project")
        if gone(studio, to):
            raise studio_base.Conflict(agent["name"] + " has stopped. Choose someone else; the note is kept")
        if room is None:
            raise studio_base.ToolError("this project has no room yet; write to " + agent["name"] + " directly instead")
        if to not in room_record["participants"]:
            studio.book.join(room, to)
        return studio.robin_post(room, text, to=[to], about=about)
    if maker and room_record and maker in room_record["participants"]:
        return studio.robin_post(room, text, to=[maker], about=about)
    if maker:
        return studio.robin_post(report_thread, text, to=[maker], about=about)
    if room:
        reading_lead(studio, world)
        return studio.robin_post(room, text, about=about)
    raise studio_base.ToolError("no agent in TAKAMA made this file and its project has no room yet; "
                               "write to an agent in a room instead")


# -- looks from Kibun, and dropped references ------------------------------------------------------

KIBUN_LOOK_ACTIONS = ("kibun_directions", "kibun_look_preview", "kibun_look_apply")


def kibun_look_action(studio, vault, name, body):
    """Set a project's look from a Kibun Direction. Preview writes nothing; apply writes ``Look.md`` and, when asked,
    copies up to three images. Only the owner's routes reach it."""
    if vault is None:
        raise studio_base.ToolError("setting a look needs a vault")
    if name == "kibun_directions":
        return {"directions": kibun_look.directions(vault)}
    if name == "kibun_look_preview":
        return kibun_look.preview(vault, body.get("direction"))
    if name == "kibun_look_apply":
        copy = body.get("copy_images", False)
        if not isinstance(copy, bool):
            raise studio_base.ToolError("copy_images is true or false")
        return kibun_look.apply(studio, vault, body.get("world"), body.get("direction"), copy)
    raise studio_base.ToolError("unknown action")


def announce_references(studio, refs, world_id, ref_ids, *, thread=None, text=None):
    """One line in the project's room for files the owner just dropped. Its recipients never come from the generated
    line: a folder named @Main must not address anyone."""
    records = [refs.get(r) for r in ref_ids or []]
    if not records or any(r["world"] != world_id for r in records):
        raise studio_base.ToolError("name references just added to this project")
    target = thread or studio.project_room(world_id)
    files = [{"path": r["path"]} for r in records if r.get("path")]
    links = [r["url"] for r in records if r.get("url")]
    folders = sorted({r["folder"] for r in records})
    line = text or ("Added " + str(len(records)) + (" reference" if len(records) == 1 else " references")
                    + " to " + " and ".join(folders) + ".")
    folder = folders[0]
    if links:
        line += "\n\nLinks: " + " ".join(links)
    if target is None:
        studio.note("Robin added " + str(len(records)) + " references to " + folder, world=world_id)
        return {"posted": False}
    room = studio.room(target)
    if room is None or studio.book.thread(target)["world"] != world_id:
        raise studio_base.ToolError("announce references in one of this project's rooms")
    if text:
        to, joined = studio._room_recipients(room, studio_base.ROBIN, text, None)
        for agent_id in joined:
            studio.book.join(target, agent_id)
    else:
        to = [room["lead"]] if room.get("lead") else []
    return studio.robin_post(target, line, kind="references", attachments=files or None, to=to)


# -- the owner's actions ---------------------------------------------------------------------------


def main_record(studio):
    """The Main agent's raw record, or ``None`` if it has never been started."""
    for agent in list(studio.agents().values()):
        if agent["role"] == "main":
            return agent
    return None


def act(studio, name, body, *, open_terminal, adapters):
    """Run one of the owner's actions. Returns its entry, or {}."""
    if name == "post":
        text = body.get("text")
        if isinstance(text, str) and text.startswith(hermes_main.PREFIX):
            session, _, message = text[len(hermes_main.PREFIX):].partition("\n")
            main = main_record(studio)
            if (not main or main["provider"] != "hermes" or not session or main.get("session") != session
                    or body["thread"] != studio.desk_thread() or _agent_state(main, frozenset()) != "idle"):
                raise studio_base.Conflict("Main changed or is unavailable. Review your request again.")
            if body.get("attachments") or body.get("about") or not 0 < len(message.strip()) <= 8000:
                raise studio_base.ToolError("Hermes takes up to 8,000 characters of text only.")
            budget = hermes_main.budget(studio, main).get("hermes_budget")
            if not budget or min(budget.values()) <= 0:
                raise studio_base.ToolError("No calls available for this Hermes task. Check Main's limits.")
            return studio.robin_post(body["thread"], message, to=[main["id"]], hermes_session=session)
        if body.get("thread") == studio.desk_thread() and (main_record(studio) or {}).get("provider") == "hermes":
            raise studio_base.ToolError("Review this text in Aki’s Hermes composer before sending.")
        return studio.robin_post(body["thread"], body["text"], reply_to=body.get("reply_to"),
                               attachments=body.get("attachments"), about=body.get("about"))
    if name == "decide":
        # no option: the reason is the answer
        return studio.robin_decide(body["entry"], body.get("option"), body.get("reason"))
    if name == "reports":
        return reports_page(studio, world=body.get("world"), before=body.get("before"),
                            limit=body.get("limit", REPORT_PAGE))
    if name == "changes":
        return studio.robin_changes(body["entry"], body["text"])
    if name == "release":
        return studio.release(body["agent"])
    if name == "terminal":
        agent = studio.agent(body["agent"])
        if not agent.get("session"):
            raise studio_base.Conflict("agent has no session to attach to")
        adapter = adapters.get(agent["provider"])
        if adapter is None:
            raise studio_base.ToolError("no provider adapter for " + str(agent["provider"]))
        if (agent.get("policy") or 0) < launch_mod.POLICY:
            raise studio_base.Conflict(agent["name"] + "'s permissions predate a security update; start it again")
        # attaching to a stopped session drops its limits
        if getattr(adapter, "needs_live_process", False) and not adapter.alive(agent["session"]):
            raise studio_base.Conflict(agent["name"] + " is not running; open its terminal in TAKAMA")
        argv = (adapter.interactive_argv(agent["session"], cwd=agent.get("cwd"), flags=agent.get("flags") or [])
                if hasattr(adapter, "interactive_argv") else adapter.attach_command(agent["session"]))
        command = open_terminal(argv)
        try:
            studio.note(agent["name"] + ": terminal opened", agent=agent["id"], world=agent.get("world"))
        except Exception:
            pass
        return {"opened": True, "command": command}
    raise studio_base.ToolError("unknown action")


# -- how agents and projects are shown -------------------------------------------------------------


HANDOFF_BEHIND_POSTS = 3  # entries written since it was saved


def handoff_file(vault, rel):
    """The handoff file's full path, or None when the seat keeps none or it points outside the vault."""
    if not rel or vault is None:
        return None
    try:
        base = Path(vault).resolve()
        full = (base / rel).resolve()
        full.relative_to(base)
    except (OSError, ValueError):
        return None
    return full


def _recent_posts(studio):
    """The times, in seconds, of the entries each agent with a handoff file wrote."""
    out = {agent["id"]: [] for agent in list(studio.agents().values()) if agent.get("handoff")}
    for entry in list(studio.store.tables.get("thread_entries", {}).values()):
        times = out.get(entry.get("from"))
        if times is None:
            continue
        try:
            when = datetime.fromisoformat(entry["at"])
        except (KeyError, TypeError, ValueError):
            continue
        times.append((when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp())
    return out


def handoff_view(studio, agent, recent):
    """``{path, written_at, behind}`` for an agent with a handoff file, else None. ``behind``: it has written at least
    ``HANDOFF_BEHIND_POSTS`` entries since."""
    rel = agent.get("handoff")
    if isinstance(rel, dict):
        rel = rel.get("path")
    if not rel:
        return None
    full = handoff_file(getattr(studio, "vault", None), rel)
    try:
        mtime = full.stat().st_mtime if full is not None else None
    except OSError:
        mtime = None
    written = datetime.fromtimestamp(mtime, timezone.utc).isoformat() if mtime else None
    newer = sum(mtime is None or t > mtime for t in recent.get(agent["id"], []))
    return {"path": rel, "written_at": written, "behind": newer >= HANDOFF_BEHIND_POSTS}


def _agent_view(agent, attached, studio, recent, did, asleep):
    """One agent as the page shows it. ``recent`` is from ``_recent_posts``, ``did`` each agent's last activity."""
    turn = getattr(studio, "turns", {}).get(agent["id"])
    if turn and not agent.get("busy"):
        agent = {**agent, "busy": True, "busy_since": turn}
    seat = _agent_state(agent, attached)
    context = agent.get("context")
    if context:
        context = {**context, "estimate": agent.get("provider") == "claude" and not context.get("window_reported", False)}
    waiting = studio.waiting.get(agent["id"])
    return {
        "id": agent["id"], "name": agent["name"], "role": agent["role"],
        "world": agent.get("world"), "parent": agent.get("parent"),
        "provider": agent.get("provider"), "model": agent.get("model"), "effort": agent.get("effort"),
        "state": seat, "asleep": bool(asleep is not None and agent.get("session") and not agent.get("busy")
                                      and seat in ("idle", "held") and asleep(agent)), "activity": did.get(agent["id"], ""),
        "session": agent.get("session"), "grant": agent.get("grant"),
        **hermes_main.budget(studio, agent),
        "looking": spatial.looking(studio, agent["id"]),
        "color": (studio.store.tables.get("space_profiles", {}).get(agent["id"]) or {}).get("color"),  # the one it chose
        "busy": bool(agent.get("busy") or seat == "running"), "since": agent.get("first_turn") or agent.get("busy_since"), "waiting_on": studio.book.names.get(waiting),
        "hold": _hold_reason(agent) if seat == "held" else None,
        "preset": agent.get("preset"), "handoff": handoff_view(studio, agent, recent), "context": context,
        "compacting": bool((agent.get("handoff_ask") or {}).get("compact")),
        "wakes": bool(agent.get("stopped") and not agent.get("failed") and agent.get("rest") != "robin"),
        "queued": (agent.get("wake_owed") or {}).get("why") if seat == "resting" else None,
        "limit": _limit_lifts(agent, seat),
        "error": failure_text(agent),
        **({"koma": koma_kit.state(studio, agent["id"])} if agent.get("role") == "worker" else {}),
    }


def failure_text(agent):
    """Why a seat failed, in words: the recorded reason without its Python wrapper."""
    raw = agent.get("failed")
    if not raw:
        return None
    match = re.match(r"^\w+\((['\"])(.*)\1\)$", str(raw), re.S)
    return (match.group(2) if match else str(raw))[:200]


def _hold_reason(agent):
    """Why a held agent waits: the owner held it, the loop budget paused it, or its last run is uncertain."""
    paused = agent.get("paused")
    if paused == studio_base.HELD_BY_ROBIN:
        return "robin"
    if paused == studio_base.HELD_BY_PM:
        return "pm"
    if paused:
        return "budget"
    return "review" if agent.get("held_uncertain") else None


def _limit_lifts(agent, seat):
    """When the usage limit this seat waits for lifts, or None."""
    until = (agent.get("cooldown") or {}).get("until")
    if not until or not (seat == "held" or seat == "resting" and agent.get("rest") == "limit"):
        return None
    return datetime.fromtimestamp(until, timezone.utc).isoformat()


def _agent_state(agent, attached):
    if agent.get("retired"):
        return "retired"  # its world was closed; it keeps its handoff
    if agent.get("failed"):
        return "failed"
    if agent.get("stopped"):
        return "resting"  # no session now; a message wakes it
    if agent.get("held_uncertain") or agent.get("paused"):
        return "held"
    session = agent.get("session")
    if session is not None and _is_attached(attached, agent.get("provider"), session):
        return "attached"
    if agent.get("busy"):
        return "running"
    if session is None:
        return "running" if agent.get("first_turn") else "launching"
    return "idle"


def _is_attached(attached, provider, session):
    return attached == attach.ATTACHED_ALL or (provider, session) in attached


def _world_view(world_id, record, agents_out, needs):
    folder = record.get("folder")
    world_agents = [a for a in agents_out if a["world"] == world_id]
    return {
        "id": world_id, "name": record.get("name") or world_id, "folder": folder,
        "planet": record.get("planet") or _stable_planet(world_id),
        "color": record.get("color") or worlds_mod.stable_color(world_id),
        "parent": record.get("parent"),
        "state": _world_state(world_id, world_agents, needs),
        "handoff": _handoff(folder) if folder else None,
    }


def _cleanup(studio, folder, **how):
    """The clean-up the vault's state script calls due for a project's folder: {"since", "after", "steps"}, or None."""
    vault = getattr(studio, "vault", None)
    return designos.cleanup_of(studio, vault, folder, **how) if vault and folder else None


def cleanup_view(studio, world_id):
    """What the page asks when the owner wants to hand a project's clean-up to its lead: ``due`` is {"since", "after"}
    or None, ``steps`` the vault's note, ``task`` the words for the lead, None when that note cannot be read. Only reads:
    the owner sends the words himself."""
    record = studio.store.tables.get("worlds", {}).get(world_id)
    if record is None or world_id == DESK_WORLD or record.get("closed"):
        raise studio_base.ToolError("unknown project")
    due = _cleanup(studio, record.get("folder"), wait=True)
    if not due:
        return {"world": world_id, "due": None, "steps": None, "task": None}
    return {"world": world_id, "due": {"since": due["since"], "after": due["after"]}, "steps": due["steps"],
            "task": designos.cleanup_task(studio.vault, due)}


def _stable_planet(world_id):
    index = int(hashlib.sha256(world_id.encode("utf-8")).hexdigest(), 16) % len(PLANETS)
    return PLANETS[index]


def _world_state(world_id, world_agents, needs):
    if not world_agents:
        return "none"
    if any(need["world"] == world_id for need in needs):
        return "needs"
    if any(a["state"] == "attached" for a in world_agents):
        return "attached"
    if any(a["state"] == "running" or (a["state"] == "background" and a.get("busy")) for a in world_agents):
        return "running"
    return "idle"


def _handoff(folder):
    path = Path(folder) / "TAKAMA" / "handoff.md"
    try:
        stat = path.stat()
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    line = ""
    for raw in text.splitlines():
        candidate = raw.strip()
        if candidate and not candidate.startswith("#"):
            line = candidate[:HANDOFF_MAX]
            break
    updated_at = datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()
    return {"updated_at": updated_at, "line": line}


# -- what needs the owner --------------------------------------------------------------------------


def _needs(studio, agents_by_id, reports=None):
    """What waits for the owner, from every thread: decisions, needs in reports, Main or a project's lead that failed, and
    held agents. A worker he paused himself asks nothing."""
    asked = [e for e in studio.book.of_kind("decision") if studio_base.ROBIN in (e.get("to") or [])]
    place = {thread_id: i for i, thread_id in enumerate(list(studio.store.tables.get("threads", {})))}
    asked.sort(key=lambda e: (place[e["thread"]], e["seq"]))
    needs = [_decision_need(studio, entry, agents_by_id) for entry in _open_items(studio, asked)]
    for item in reports if reports is not None else _report_items(studio, agents_by_id):
        if item["needs"]:
            needs.append({"kind": "report_need", "entry": item["entry"], "thread": item["thread"],
                          "agent": item["agent"], "world": item["world"], "title": item["needs"]})
    for agent in agents_by_id.values():
        if agent["state"] == "failed" and _leads(studio, agent):
            needs.append({"kind": "failed", "entry": None, "thread": None, "agent": agent["id"], "world": agent["world"],
                          "title": (agent["name"] + (" stopped after an error: " if agent["session"] else " could not start: ")
                                    + str(agent["error"]))[:TITLE_MAX],
                          "why": agent["error"], "at": (studio.agents().get(agent["id"]) or {}).get("failed_at")})
        if agent["state"] == "held":
            paused = (studio.agents().get(agent["id"]) or {}).get("paused")
            if paused == studio_base.HELD_BY_ROBIN and agent["role"] == "worker":
                continue
            if paused == studio_base.HELD_BY_ROBIN:
                title = agent["name"] + " is on hold: you held it. Release to let it continue"
            elif paused == studio_base.HELD_BY_PM:
                title = agent["name"] + " is paused by its PM. Release to let it continue"
            elif paused and paused.startswith(studio_base.USAGE_LIMIT):
                title = agent["name"] + " reached its usage limit and goes on by itself at " + paused[len(studio_base.USAGE_LIMIT):]
            elif paused:
                title = (agent["name"] + " paused: its conversation hit the loop budget (" + paused
                         + "). Release to let it continue")
            else:
                title = agent["name"] + " is held; review before releasing it"
            needs.append({"kind": "held", "entry": None, "thread": None, "agent": agent["id"],
                         "world": agent["world"], "title": title[:TITLE_MAX]})
    return needs


def _leads(studio, agent):
    """Whether this is Main or the lead of its project. Hotaru says himself when he can't be reached."""
    if agent["role"] == "main":
        return agent["id"] == studio.main_id()
    return agent["role"] == "pm" and not resident_home.is_resident(agent) and (studio.project_pm(agent["world"]) or {}).get("id") == agent["id"]


def _open_items(studio, entries):
    """The decisions and reports among ``entries`` that nobody has answered."""
    return [e for e in entries if e["kind"] in ("decision", "report") and not studio.book.replies_to(e["id"])]


def _decision_need(studio, entry, agents_by_id):
    """A decision as a need. Its project is the one the card names, else its agent's, else its thread's."""
    agent = agents_by_id.get(entry["from"])
    return {"kind": "decision", "entry": entry["id"], "thread": entry["thread"], "agent": entry["from"],
            "world": _asked_about(studio, entry) or (
                agent["world"] if agent else (studio.book.thread(entry["thread"]) or {}).get("world")),
            "title": _first_line(_entry_text(studio, entry))}


def _asked_about(studio, entry):
    """The open project a card names, when TAKAMA or Main asks about one from somewhere else, or None."""
    world = entry.get("close_world") or next(
        (entry[card].get("world") for card in ("signal", "run_request") if entry.get(card)), None)
    record = studio.store.tables.get("worlds", {}).get(world) if world else None
    return world if record and not record.get("closed") else None


def _entry_status(studio, entry):
    if entry["kind"] == "decision":
        return "taken_back" if studio.book.taken_back(entry["id"]) else "answered" if studio.book.replies_to(entry["id"]) else "open"
    if entry["kind"] == "report":
        return studio.report_status(entry["id"])
    return None
