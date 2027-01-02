"""Group's cards: for each project, the one thing its owner sees first, what else waits there, and what came before."""
from __future__ import annotations

import re
from pathlib import PurePosixPath

from agents import resident_home
from core.studio_base import HOST_SENDER, ROBIN
from server import owner_api
from studio import group

DESK = "desk"
STILLS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif")
PICTURES = STILLS + (".mp4", ".mov", ".webm", ".m4v")
POINTS = 3
BEFORE = 5
# How many settled messages of each project, and of Main's own lines, the chat keeps in sight.
EARLIER = 12
HEARD = 12
NOTES = 3
_BULLET = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+(.+)$")
_CLOSING = re.compile(r"^\W*(?:what i need from you|nothing needed)\b", re.I)
_RULE = re.compile(r"^[\s|:*_=-]+$|^\s*(?:```|~~~|\|)")  # a line, a table or a block of code
_NAMED = re.compile(r"`([^`\n]+/[^`\n/]+\.\w{2,5})`")


def _short(text, most):
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"


def words(text):
    """A report's own first words and at most three of its bullets, without their Markdown marks."""
    said, points, fold = [], [], False
    for line in str(text or "").splitlines():
        if "<details" in line:
            fold = True
        if "</details>" in line:
            fold = False
            continue
        if fold or not line.strip() or _RULE.match(line):
            continue
        if _CLOSING.match(line):
            break
        bullet = _BULLET.match(line)
        if bullet:
            if len(points) < POINTS:
                points.append(_short(owner_api.plain(bullet.group(1)), 150))
        elif not points and len(said) < 2:
            said.append(owner_api.plain(line))
    text = " ".join(s if s[-1] in ".!?:…" else s + "." for s in said if s)
    return _short(text, 240), [p for p in points if p]


class _Reader:
    """Entries as cards show them. ``full``: give their whole words too."""

    def __init__(self, studio, pictures):
        self.studio, self.pictures, self.book, self.full = studio, pictures, studio.book, False
        self.entries = studio.store.tables.get("thread_entries", {})

    def text(self, entry):
        return owner_api._entry_text(self.studio, entry).strip()

    def name(self, sender):
        return "Robin" if sender == ROBIN else "TAKAMA" if sender == HOST_SENDER else self.book.names.get(sender, sender)

    def files_of(self, entry):
        """What a report hands in, or a question names: files that exist, each once."""
        listed = [r["path"] for r in entry.get("receipts") or [] if r.get("exists") and not r.get("folder")]
        listed += [a["path"] for a in entry.get("attachments") or []]
        return list(dict.fromkeys(listed + _NAMED.findall(self.text(entry))))

    def pictures_of(self, entry):
        """The pictures to look at: the takes the options pick, else those it names, else its page's own picture."""
        picks = []
        for index, ids in enumerate(entry.get("option_takes") or []):
            take = self.studio.takes.get(ids[0]) if ids else None
            path = (take or {}).get("shared") or (take or {}).get("path")
            if path:
                picks.append({"path": path, "label": (entry.get("options") or [])[index]})
        if picks:
            return picks
        found = [{"path": p} for p in self.files_of(entry) if PurePosixPath(p).suffix.lower() in PICTURES]
        page = self.pictures.of(entry["id"]) if self.pictures is not None else None
        return ([{"path": page["picture"], "page": page["page"]}] if page else []) + found[:4]

    def last_shown(self, entry):
        """What the one who asks handed in last, when the question itself shows nothing, with when: ``earlier``."""
        for other in reversed(self.book.entries(entry["thread"])):
            if other["from"] == entry["from"] and other["kind"] == "report" and other["seq"] < entry["seq"]:
                shown = self.pictures_of(other)
                if shown:
                    return [{**shown[0], "earlier": other["at"]}]
        return []

    def item(self, kind, entry, **more):
        said, points = words(self.text(entry))
        if self.full:
            more = {"full": self.text(entry), **more}
        whole = self.text(entry)
        return {"kind": kind, "key": entry["id"], "entry": entry["id"], "thread": entry["thread"], "seq": entry["seq"],
                "agent": entry["from"], "name": self.name(entry["from"]), "at": entry["at"], "text": said, "points": points,
                "more": len(whole) > len(said) + sum(len(p) for p in points) + 60,
                "pictures": self.pictures_of(entry), "open": self.files_of(entry)[:6], "options": [], **more}


def _question(read, need):
    """One thing from Waiting for you, as a card shows it."""
    entry = read.entries.get(need.get("entry") or "")
    base = {"kind": "question", "need": need["kind"], "key": need.get("entry") or need["kind"] + ":" + str(need.get("agent")),
            "entry": need.get("entry"), "thread": need.get("thread"), "agent": need.get("agent"),
            "name": read.name(need.get("agent")), "at": need.get("at") or (entry or {}).get("at") or "", "text": need["title"],
            "points": [], "pictures": [], "open": [], "options": []}
    if need["kind"] == "decision" and entry:
        text = read.text(entry)
        base.update(read.item("question", entry), need="decision", text=text, points=[], options=list(entry.get("options") or []),
                    pictures=read.pictures_of(entry) or read.last_shown(entry))
    elif need["kind"] == "report_need" and entry:
        said, points = words(read.text(entry))
        base.update(read.item("question", entry), need="report_need", text=need["title"], points=points, said=said)
    return base


def _new_words(read, thread, seen, main=False):
    """The last thing said to the owner here that he has not seen or answered, with what he had asked. Only a plain line of
    his answers what was said before it: an answer to a question or a report, references, and a note on a file do not."""
    entries = read.book.entries(thread)
    mine = [e for e in entries if e["from"] == ROBIN and e["kind"] != "acceptance" and (not main or e["to"])]
    last = max((e["seq"] for e in mine if e["kind"] == "message" and not e.get("about")), default=0)
    said = [e for e in entries if e["from"] not in (ROBIN, HOST_SENDER) and e["kind"] == "message" and e["seq"] > max(seen, last)
            and (not e["to"] or ROBIN in e["to"])]
    if not said:
        return None
    asked = next((e for e in reversed(mine) if e["seq"] < said[-1]["seq"]), None)
    return read.item("reply", said[-1], asked=group.own_words(read.text(asked))[:400] if asked else None)


def _waiting_for(read, thread, main):
    """What the owner last asked Main in Group, while the answer is on its way."""
    entries = read.book.entries(thread)
    mine = [e for e in entries if e["from"] == ROBIN and main in e["to"]]
    if not mine or any(e["from"] == main and e["seq"] > mine[-1]["seq"] for e in entries):
        return None
    return {"text": group.own_words(read.text(mine[-1]))[:400], "at": mine[-1]["at"]}


def _answer(read, entry_id, kinds=None):
    """What the owner answered to this entry, and when: ``{answer, answered}``, or nothing."""
    said = [r for r in read.book.replies_to(entry_id) if r["from"] == ROBIN and (kinds is None or r["kind"] in kinds)]
    return {"answer": read.text(said[0])[:400], "answered": said[0]["at"]} if said else {}


def _before(read, team, reports, shown, most=BEFORE):
    """What was settled here, newest first: reports that were read, with what he answered, and questions with their answers."""
    out = []
    for report in reports:
        if report["entry"] not in shown and report["status"] != "unread":
            out.append({**read.item("result", read.entries[report["entry"]]), "status": report["status"],
                        **_answer(read, report["entry"], ("answer", "changes"))})
        if len(out) >= most:
            break
    asked = [e for e in read.book.of_kind("decision") if e["from"] in team and read.book.replies_to(e["id"])
             and not read.book.taken_back(e["id"])]
    for entry in sorted(asked, key=lambda e: e["at"], reverse=True)[:most]:
        answer = _answer(read, entry["id"]) or {"answer": read.text(read.book.replies_to(entry["id"])[0])[:400]}
        out.append(read.item("question", entry, need="decision", **answer))
    return sorted(out, key=lambda i: i["at"], reverse=True)[:most]


def _kept(read, shown):
    """The agents' lines the owner saw or replied to in Main Group, for each project: they stay in the chat."""
    out = {}
    for entry_id, record in read.studio.store.tables.get(group.KEPT, {}).items():
        entry = read.entries.get(entry_id)
        if entry is not None and entry_id not in shown:
            out.setdefault(record["world"], []).append(entry)
    return {world: sorted(entries, key=lambda e: e["at"])[-EARLIER:] for world, entries in out.items()}


def _asked(read, entry):
    """The owner's last line before this one in its conversation, as he typed it."""
    mine = [e for e in read.book.entries(entry["thread"]) if e["from"] == ROBIN and e["kind"] == "message" and e["seq"] < entry["seq"]]
    return group.own_words(read.text(mine[-1]))[:400] if mine else None


def _quote(read, entry_id):
    """The message one of his lines replies to: whose project, and its first words."""
    entry = read.entries.get(entry_id or "")
    if entry is None:
        return None
    world = (read.book.thread(entry["thread"]) or {}).get("world") or DESK
    said = words(read.text(entry))[0] or owner_api.plain_title(read.text(entry))
    return {"world": world, "text": _short(said, 160)}


def view(studio, state, pictures=None, world=None):
    """Every card, in the order the owner reads them, and his last notes. ``world`` adds what came before in that project, and the whole
    words of its messages."""
    read, seen = _Reader(studio, pictures), studio.store.tables.get(group.SEEN, {})
    reports, open_worlds = owner_api._report_items(studio), {w["id"] for w in state["worlds"]}
    main, own = state["main"], group.thread(studio)
    agents = {a["id"]: a for a in state["agents"]}
    his = next((a["world"] for a in state["agents"] if resident_home.is_resident(a)), None)
    needs, handed = {}, {}
    for need in state["needs"]:
        place = need["world"] if need["world"] in open_worlds else DESK
        read.full = place == world
        needs.setdefault(place, []).append(_question(read, need))
    for report in reports:
        handed.setdefault(report["world"] if report["world"] in open_worlds else DESK, []).append(report)
    cards, kept = [], None
    for place in [*state["worlds"], {"id": DESK, "name": "Main"}]:
        read.full = place["id"] == world
        id_, lead = place["id"], main if place["id"] == DESK else (studio.project_pm(place["id"]) or {}).get("id")
        # nothing else here is read until a failed lead starts again
        asked = sorted(needs.get(id_, []), key=lambda i: (i["need"] != "failed", i["at"] or "~"))
        # Hotaru's world shows only when he asks
        if id_ == his and not asked:
            continue
        asking = {i["entry"] for i in asked}
        news = []
        # the newest unread report of each agent
        for report in {r["agent"]: r for r in reversed(handed.get(id_, [])) if r["status"] == "unread"}.values():
            if report["entry"] not in asking:
                entry = read.entries[report["entry"]]
                news.append(read.item("idea" if entry.get("idea") else "result", entry, idea=entry.get("idea")))
        thread = own if id_ == DESK else studio.project_room(id_)
        said = _new_words(read, thread, seen.get(thread, 0), main=id_ == DESK) if thread else None
        if said:
            news.append(said)
        items = asked + sorted(news, key=lambda i: i["at"], reverse=True)
        busy = [a["id"] for a in state["agents"] if a["world"] == id_ and (a["busy"] or a["state"] in ("running", "launching"))]
        waits = _waiting_for(read, own, main) if id_ == DESK and own and main else None
        queued = [a["id"] for a in state["agents"] if (a["world"] or DESK) == id_ and a.get("queued")]
        section = "needs" if asked else "new" if news else "work" if busy or waits or queued else "quiet"
        # Main's card shows only with something in it
        if id_ == DESK and section in ("work", "quiet") and not waits:
            continue
        card = {"world": id_, "name": place["name"], "lead": lead, "section": section, "busy": busy, "thread": thread,
                "items": items, "state": (agents.get(lead) or {}).get("state"), "waits": waits, "queued": queued}
        team, shown = {a["id"] for a in state["agents"] if (a["world"] or DESK) == id_}, {i["entry"] for i in items}
        if world == id_:
            card["before"] = _before(read, team, handed.get(id_, []), shown)
        if kept is None:
            kept = _kept(read, {i["entry"] for items in needs.values() for i in items})
        # Main's own lines here come as ``heard``
        lines = [] if id_ == DESK else [read.item("reply", e, asked=_asked(read, e)) for e in kept.get(id_, []) if e["id"] not in shown]
        settled = _before(read, team, handed.get(id_, []), shown, EARLIER) + lines
        card["earlier"] = sorted(settled, key=lambda i: i["at"])[-EARLIER:]
        read.full = False
        cards.append(card)
    order = {"needs": 0, "new": 1, "work": 2, "quiet": 3}

    # newest first, but the longest-waiting question leads
    def first(card):
        return (card["items"][0]["at"] or "~") if card["items"] else ""
    cards.sort(key=first, reverse=True)
    cards.sort(key=lambda c: (order[c["section"]], first(c) if c["section"] == "needs" else ""))
    read.full = False
    notes = [e for e in read.book.entries(own) if e["from"] == ROBIN and not e["to"]] if own else []
    said = [{**line, "text": group.own_words(read.text(read.entries[line["entry"]])), "quote": _quote(read, line["re"])}
            for line in group.said(studio)]
    heard = [e for e in read.book.entries(own) if e["from"] == main and e["kind"] == "message"][-HEARD:] if own and main else []
    read.full = world == DESK
    return {"thread": own, "cards": cards, "said": said, "heard": [read.item("reply", e) for e in heard],
            "notes": [{"entry": e["id"], "text": read.text(e), "at": e["at"]} for e in reversed(notes[-NOTES:])]}
