"""The project ledger, the run charter, and the host keeping a project going from them for days.

Ledger: one list of work items per project (table ``ledger``), mirrored to ``<project>/TAKAMA/ledger.json``.
Run charter: the owner's yes for TAKAMA to continue a project by itself for some hours. Without one nobody is woken.
Continue: while a run is on and items are open, the host wakes a quiet PM with "continue from the ledger".
A usage limit pauses a seat until it lifts; any other provider error fails it.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from core import kits
from core import messaging
from core import studio_base

STATUSES = ("open", "doing", "ready", "done", "dropped")
ACTIVE = ("open", "doing", "ready")
WORKER_STATUSES = ("doing", "ready")
OPEN_CAP = 30
TEXT_MAX = 200
EVIDENCE_MAX = 300
NOTE_MAX = 300
RECENT_DONE = 5
RUN_MAX_HOURS = 7 * 24
NUDGE_MINUTES = 15
NUDGES_PER_DAY = 48
BOUNDARY = 0.45          # context share; then a finished item rests the seat
COOLDOWN_DEFAULT = 60 * 60
COOLDOWN_MIN = 5 * 60
COOLDOWN_MAX = 24 * 60 * 60
TICK_EVERY = 30.0
GO_ON = "The usage limit that cut off your last turn has lifted. Go on with that work."
RUN_YES, RUN_NO = "Yes, keep it going", "No"
MIRROR = "ledger.json"
OWNER_ACTIONS = ("ledger", "ledger_add", "ledger_update", "run_set", "run_stop")

_LIMIT = re.compile(r"usage limit|rate[- ]limit|too many requests|\b429\b|quota|limit (?:has been )?reached|"
                    r"hit your (?:[\w-]+ ){0,3}limit|limit will reset|resets? (?:at|in)|try again (?:in|later|after)|overloaded",
                    re.IGNORECASE)
_NOT_A_LIMIT = re.compile(r"credit balance|billing|log ?in|logged out|sign ?in|authenticat|api key|unauthori",
                          re.IGNORECASE)
_IN = re.compile(r"\bin\s+(\d+(?:\.\d+)?)\s*(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h)\b", re.IGNORECASE)
_AT = re.compile(r"\b(?:at|resets?)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b(?:\s*\((\w+/[\w/+-]+)\))?", re.IGNORECASE)


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def _clock(timestamp):
    """The Mac's local time, HH:MM."""
    return datetime.fromtimestamp(timestamp).strftime("%H:%M")


def _clean(text, limit):
    return " ".join(str(text or "").split())[:limit]


# -- reading a usage limit -------------------------------------------------------------------------

def _zone(name):
    """The time zone an error names, or None for the Mac's own."""
    try:
        return ZoneInfo(name) if name else None
    except (ValueError, OSError, KeyError):
        return None


def cooldown_for(error, *, now=None):
    """Seconds until a provider's usage limit lifts, read from its error text and kept between COOLDOWN_MIN and COOLDOWN_MAX.
    None when the error is not a usage limit."""
    text = str(error or "")
    if not _LIMIT.search(text) or _NOT_A_LIMIT.search(text):
        return None
    seconds = None
    found = _IN.search(text)
    if found:
        amount, unit = float(found.group(1)), found.group(2).lower()
        seconds = amount * (3600 if unit.startswith("h") else 60 if unit.startswith("m") else 1)
    else:
        found = _AT.search(text)
        if found and (found.group(2) or found.group(3)):
            hour, minute = int(found.group(1)), int(found.group(2) or 0)
            half = (found.group(3) or "").lower()
            if half == "pm" and hour < 12:
                hour += 12
            elif half == "am" and hour == 12:
                hour = 0
            if 0 <= hour < 24 and 0 <= minute < 60:
                zone = _zone(found.group(4))
                local = datetime.fromtimestamp(time.time() if now is None else now, zone).astimezone(zone)
                when = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
                if when <= local:
                    when += timedelta(days=1)
                seconds = (when - local).total_seconds() + 60  # a minute's margin
    if seconds is None:
        seconds = COOLDOWN_DEFAULT
    return max(COOLDOWN_MIN, min(COOLDOWN_MAX, seconds))


# -- writing into the vault ------------------------------------------------------------------------

def write_mirror(vault, rel_folder, name, data):
    """Replace ``rel_folder``/``name`` in the vault with ``data``, by a new file and a rename, never through a link."""
    if vault is None or rel_folder is None:
        return False
    folder = kits._make_dirs(os.path.realpath(str(vault)), [p for p in rel_folder.split("/") if p])
    try:
        temp = "." + name + "." + messaging.new_id("tmp") + ".tmp"
        kits._write_new(folder, temp, data)
        os.replace(temp, name, src_dir_fd=folder, dst_dir_fd=folder)
        return True
    finally:
        os.close(folder)


def append_file(vault, rel_path, data):
    """Append ``data`` to a vault file, made if missing; never through a link or into a hard-linked file."""
    parts = [p for p in rel_path.split("/") if p]
    folder = kits._make_dirs(os.path.realpath(str(vault)), parts[:-1])
    try:
        fd = os.open(parts[-1], os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o644, dir_fd=folder)
    finally:
        os.close(folder)
    try:
        info = os.fstat(fd)
        if info.st_nlink != 1:
            raise OSError("refusing a hard-linked file")
        os.write(fd, data)
    finally:
        os.close(fd)


class Keeper:
    """The ledger, the run charters and the continues (``Host.keeper``)."""

    def __init__(self, host, *, clock=time.time):
        self.host = host
        self.studio = host.studio
        self.clock = clock
        self.lock = threading.RLock()
        self._ticked = 0.0
        self.nudge_minutes = NUDGE_MINUTES
        self.nudges_per_day = NUDGES_PER_DAY

    # -- the store ---------------------------------------------------------------------------------

    def _table(self, name):
        return self.studio.store.tables.get(name, {})

    def _book(self, world):
        return self._table("ledger").get(world) or {"items": {}, "next": 1}

    def _active(self, world):
        """The project's unfinished items."""
        return [i for i in self._book(world)["items"].values() if i["status"] in ACTIVE]

    def _world(self, world):
        record = self._table("worlds").get(world) if isinstance(world, str) else None
        if record is None or world == "desk" or record.get("closed"):
            raise studio_base.ToolError("Name an open project.")
        return record

    # -- the ledger --------------------------------------------------------------------------------

    def view(self, world, *, recent=RECENT_DONE):
        """What a seat loads: the open items, oldest first, the last few finished, the counts and the run."""
        items = sorted(self._book(world)["items"].values(), key=lambda i: i["n"])
        finished = [i for i in items if i["status"] in ("done", "dropped")]
        return {"world": world,
                "open": [self._item_view(i) for i in items if i["status"] in ACTIVE],
                "recent_done": [self._item_view(i) for i in sorted(finished, key=lambda i: i["updated"])[-recent:]],
                "counts": {s: sum(1 for i in items if i["status"] == s) for s in STATUSES},
                "run": self.run_view(world)}

    @staticmethod
    def _item_view(item):
        return {k: item.get(k) for k in ("id", "text", "status", "evidence", "note", "by", "updated_at")}

    def add(self, world, text, *, by):
        self._world(world)
        text = _clean(text, TEXT_MAX + 1)
        if not 3 <= len(text) <= TEXT_MAX:
            raise studio_base.ToolError("An item is 3-" + str(TEXT_MAX) + " characters: one piece of work, done when "
                                       "something specific exists.")
        with self.lock:
            book = self._book(world)
            if len(self._active(world)) >= OPEN_CAP:
                raise studio_base.ToolError("The ledger already has " + str(OPEN_CAP) + " open items: finish, merge "
                                           "or drop some first.")
            n = book["next"]
            item = {"id": "L" + str(n), "n": n, "text": text, "status": "open", "evidence": None, "note": None,
                    "by": by, "created_at": _now_iso(), "updated_at": _now_iso(), "updated": self.clock()}
            book = {"items": {**book["items"], item["id"]: item}, "next": n + 1}
            self.studio.store.commit({"ledger": {world: book}})
        self._mirror(world)
        return self._item_view(item)

    def update(self, world, item_id, *, status=None, evidence=None, note=None, by, role, agent=None):
        """Move an item on. A worker may only start one or mark it ready; ready and done need evidence, except from the owner; a
        finished item stays finished. ``reopened`` counts returns from ready, for the loop signal."""
        self._world(world)
        if status is not None and status not in STATUSES:
            raise studio_base.ToolError("status is one of " + ", ".join(STATUSES))
        if role == "worker" and status not in (None,) + WORKER_STATUSES:
            raise studio_base.ToolError("a worker starts an item (doing) or marks it ready with evidence; its PM "
                                       "judges it done")
        evidence = _clean(evidence, EVIDENCE_MAX) or None
        note = _clean(note, NOTE_MAX) or None
        with self.lock:
            book = self._book(world)
            item = book["items"].get(str(item_id or ""))
            if item is None:
                raise studio_base.ToolError("No item " + str(item_id) + " in this project's ledger.")
            if item["status"] in ("done", "dropped") and role != "robin":
                raise studio_base.ToolError(item["id"] + " is already " + item["status"] + "; add a new item instead")
            final = evidence or item.get("evidence")
            if status in ("ready", "done") and not final and role != "robin":
                raise studio_base.ToolError("say where the result is: evidence is a file path, a take, or a score")
            reopened = item.get("reopened", 0) + (1 if item["status"] == "ready" and status in ("open", "doing") else 0)
            seat = self.studio.agents().get(agent or "") or {}
            item = {**item, "status": status or item["status"], "evidence": final, "note": note or item.get("note"),
                    "by": by, "updated_at": _now_iso(), "updated": self.clock(), "reopened": reopened,
                    "agent": agent, "session": seat.get("session")}
            self.studio.store.commit({"ledger": {world: {**book, "items": {**book["items"], item["id"]: item}}}})
        self._mirror(world)
        return self._item_view(item)

    def _mirror(self, world):
        """Write ``<project>/TAKAMA/ledger.json`` for people and other tools."""
        rel = self.studio._project_rel(world)
        if rel is None:
            return
        view = self.view(world)
        data = {"note": "Kept by TAKAMA (the host); seats change it with the ledger tool. Finished items older than "
                        "the last " + str(RECENT_DONE) + " are in TAKAMA's own record.", **view}
        try:
            write_mirror(self.host.vault, rel + "/TAKAMA", MIRROR,
                         (json.dumps(data, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
        except OSError as exc:
            self.studio.note("TAKAMA could not write the ledger file: " + type(exc).__name__, world=world)

    def tool(self, caller, args):
        """The ``ledger`` tool: read, add or update, in the caller's own project. Main names one."""
        me = self.studio.agent(caller)
        role = me["role"]
        world = args.get("world") if role == "main" else me.get("world")
        if role != "main" and args.get("world") not in (None, world):
            raise studio_base.ToolError("you keep the ledger of your own project only")
        action = args.get("action") or "read"
        if action == "read":
            self._world(world)
            return self.view(world)
        if action == "add":
            if role == "worker":
                raise studio_base.ToolError("a worker asks its PM to add an item")
            return self.add(world, args.get("text"), by=me["name"])
        if action == "update":
            item = self.update(world, args.get("item"), status=args.get("status"), evidence=args.get("evidence"),
                               note=args.get("note"), by=me["name"], role=role, agent=caller)
            if item["status"] in ("ready", "done") and role != "main":
                self.host.at_task_boundary(caller)
            return item
        raise studio_base.ToolError("action is read, add or update")

    def owner(self, name, body):
        """The owner's own actions, OWNER_ACTIONS."""
        world = body.get("world")
        if name == "ledger":
            self._world(world)
            return self.view(world)
        if name == "ledger_add":
            return self.add(world, body.get("text"), by="Robin")
        if name == "ledger_update":
            return self.update(world, body.get("item"), status=body.get("status"), evidence=body.get("evidence"),
                               note=body.get("note"), by="Robin", role="robin")
        if name == "run_set":
            return self.set_run(world, body.get("hours"), by="Robin")
        if name == "run_stop":
            return self.stop_run(world, by="Robin")
        raise studio_base.ToolError("unknown ledger action")

    # -- the run charter ---------------------------------------------------------------------------

    def run(self, world):
        return self._table("run_charters").get(world)

    def running(self, world, now=None):
        run = self.run(world)
        now = self.clock() if now is None else now
        return bool(run and not run.get("stopped") and run["until"] > now)

    def run_view(self, world):
        run = self.run(world)
        if not run:
            return None
        return {"until": datetime.fromtimestamp(run["until"], timezone.utc).isoformat(), "hours": run["hours"],
                "on": self.running(world), "by": run.get("by"), "continues_today": run.get("count", 0),
                "continues_per_day": self.per_day()}

    @staticmethod
    def _hours(hours):
        if isinstance(hours, bool) or not isinstance(hours, (int, float)) or not 1 <= hours <= RUN_MAX_HOURS:
            raise studio_base.ToolError("hours is a number from 1 to " + str(RUN_MAX_HOURS) + " (a week)")
        return float(hours)

    def set_run(self, world, hours, *, by):
        """Start a run. The signals (signals.py) read ``set`` and ``next_at_start``, the ledger's next number then."""
        record = self._world(world)
        hours = self._hours(hours)
        run = {"world": world, "hours": hours, "until": self.clock() + hours * 3600, "by": by, "set_at": _now_iso(),
               "set": self.clock(), "next_at_start": self._book(world)["next"],
               "stopped": False, "last": None, "day": None, "count": 0, "ended_said": False}
        self.studio.store.commit({"run_charters": {world: run}})
        self.studio.note(by + " let " + (record.get("name") or world) + " keep going by itself for "
                         + str(int(round(hours))) + " h: TAKAMA continues its PM from the ledger", world=world)
        self._settle_run_cards(world, "Robin already let this project run until " + _clock(run["until"]) + ".")
        return self.run_view(world)

    def _settle_run_cards(self, world, why):
        """Answer the project's open run cards as TAKAMA: answering one later would restart the run's clock."""
        s = self.studio
        done = self._table("run_confirmations")
        for entry in s.book.of_kind("decision"):
            request = entry.get("run_request") or {}
            if request.get("world") != world or entry["id"] in done or s.book.replies_to(entry["id"]):
                continue
            s.store.commit({"run_confirmations": {entry["id"]: {"answer": None, "settled": why}}})
            s.host_joins(entry["thread"])
            s.book.post(entry["thread"], studio_base.HOST_SENDER, "Settled: " + why, to=[], reply_to=entry["id"])

    def stop_run(self, world, *, by):
        run = self.run(world)
        if run:
            self.studio.store.commit({"run_charters": {world: {**run, "stopped": True}}})
            self.studio.note(by + " stopped TAKAMA keeping this project going by itself", world=world)
        return self.run_view(world)

    def propose_run(self, caller, args):
        """Main or a project's PM asks the owner, on a card, for a run of ``hours``."""
        s = self.studio
        me = s.agent(caller)
        world = args.get("world") if me["role"] == "main" else me.get("world")
        if me["role"] not in ("main", "pm"):
            raise studio_base.ToolError("Main or the project's PM asks Robin for a run")
        record = self._world(world)
        hours = self._hours(args.get("hours"))
        why = _clean(args.get("why"), 400)
        open_items = self._active(world)
        if not open_items:
            raise studio_base.ToolError("add the work to the ledger first: a run continues from its open items")
        if self.running(world):
            raise studio_base.ToolError("a run is already on until " + _clock(self.run(world)["until"])
                                       + "; TAKAMA keeps the project going, so there is nothing to ask")
        thread = s.desk_thread() if me["role"] == "main" else s.ensure_project_room(world)
        s.book.join(thread, caller)
        text = ("Let " + (record.get("name") or world) + " keep going by itself for " + str(int(round(hours)))
                + " h? TAKAMA would continue its PM from the ledger (" + str(len(open_items)) + " open items) when it "
                "goes quiet, up to " + str(self.per_day()) + " times a day; spend, anything leaving the Mac and "
                "protected documents still ask you." + (" Why: " + why if why else ""))
        entry = s.post(caller, thread, text, to=[studio_base.ROBIN], kind="decision",
                       extra={"options": [RUN_YES, RUN_NO], "run_request": {"world": world, "hours": hours}})
        return {"asked": entry["id"], "note": "TAKAMA starts the run when Robin chooses " + RUN_YES + "."}

    def run_decided(self, card, text):
        """The owner answered a run card. Only a card from Main or that project's PM counts, once."""
        s = self.studio
        request = card.get("run_request") or {}
        asker = s.agents().get(card.get("from") or "") or {}
        world = request.get("world")
        if asker.get("role") not in ("main", "pm") or (asker["role"] == "pm" and asker.get("world") != world):
            return
        with self.lock:
            if card["id"] in self._table("run_confirmations"):
                return
            s.store.commit({"run_confirmations": {card["id"]: {"answer": text}}})
        if text != RUN_YES:
            return
        if self.running(world):
            s.note("The run was already on until " + _clock(self.run(world)["until"]) + "; TAKAMA kept it as it was",
                   world=world)
            return
        try:
            self.set_run(world, request.get("hours"), by="Robin")
        except studio_base.ToolError as exc:
            s.note("The run could not start: " + str(exc), world=world)

    # -- continuing --------------------------------------------------------------------------------

    def tick(self, now=None, *, force=False):
        """From the host's loop: lift the cooldowns that are over and continue the projects whose run is on."""
        now = self.clock() if now is None else now
        if not force and now - self._ticked < TICK_EVERY:
            return []
        self._ticked = now
        self.lift_cooldowns(now)
        continued = []
        for world in list(self._table("run_charters")):
            try:
                if self._continue(world, now):
                    continued.append(world)
            except Exception as exc:
                self.studio.note("Keeping the project going failed: " + type(exc).__name__ + ": " + str(exc)[:120],
                                 world=world)
        return continued

    def per_day(self):
        """Continues a project may get today; fewer when the owner slowed every run (signals.py)."""
        slowed = self._table("settings").get("continues_per_day")
        return min(self.nudges_per_day, slowed) if isinstance(slowed, int) else self.nudges_per_day

    def _workers_cover(self, world):
        """Whether every open item is with a worker that is working now, so waking the PM would be wasted."""
        agents, items = self.studio.agents(), self._active(world)
        seats = [agents.get(i.get("agent") or "") or {} for i in items if i["status"] == "doing"]
        return bool(items) and len(seats) == len(items) and all(s.get("role") == "worker" and self.studio.in_turn(s) for s in seats)

    def _pm(self, world):
        return next((a for a in self.studio.agents().values() if a.get("role") == "pm" and a.get("world") == world
                     and not a.get("failed") and not a.get("retired")), None)

    def why_not(self, world, now=None):
        """Why the host would not continue this project now, in a few words, or None. signals.py compares these words."""
        now = self.clock() if now is None else now
        run = self.run(world)
        if not run or run.get("stopped"):
            return "no run charter"
        if run["until"] <= now:
            return "its run charter ended"
        record = self._table("worlds").get(world)
        if record is None or record.get("closed"):
            return "the project is closed"
        if not self._active(world):
            return "nothing open in the ledger"
        pm = self._pm(world)
        if pm is None:
            return "the project has no PM"
        if self.studio.in_turn(pm) or pm["id"] in (getattr(self.host, "_waking", None) or {}):
            return "its PM is working"
        if pm.get("cooldown"):
            return "its PM is waiting for a usage limit to lift"
        usage = getattr(self.host, "usage", None)
        hold = usage.hold(pm.get("provider"), now) if usage is not None else None
        if hold:
            return hold
        if pm.get("paused") or pm.get("held_uncertain"):
            return "its PM is held for Robin"
        if pm.get("rest") in ("robin", "pm"):
            return "Robin stopped its PM"
        if self._table("timers").get(pm["id"]):
            return "its PM set its own wake-up"
        if self._workers_cover(world):
            return "its workers are on every open item"
        quiet = self.nudge_minutes * 60
        turns = self._table("agent_turns").get(pm["id"]) or []
        if turns and now - max(turns) < quiet:
            return "its PM worked recently"
        if run.get("last") and now - run["last"] < quiet:
            return "it was continued recently"
        day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
        if run.get("day") == day and run.get("count", 0) >= self.per_day():
            return "today's continues are used"
        return None

    def _continue(self, world, now):
        run = self.run(world)
        why = self.why_not(world, now)
        if why == "its run charter ended" and not run.get("ended_said"):
            self.studio.store.commit({"run_charters": {world: {**run, "ended_said": True}}})
            self.studio.note("The run charter for this project ended; TAKAMA no longer continues it by itself",
                             world=world)
        if why:
            return False
        return self._post_continue(world, now)

    # why_not answers that "Continue it now" may override
    SOFT = ("its PM worked recently", "it was continued recently", "today's continues are used")

    def continue_now(self, world, now=None):
        """The owner chose "Continue it now" on a signal card: continue the PM even inside the quiet wait."""
        now = self.clock() if now is None else now
        why = self.why_not(world, now)
        if why and why not in self.SOFT and not why.startswith("the Claude plan's"):
            self.studio.note("TAKAMA could not continue the project now: " + why, world=world)
            return False
        return self._post_continue(world, now)

    def allow_more(self, world, extra):
        """The owner allowed ``extra`` more continues today."""
        run = self.run(world)
        if run:
            self.studio.store.commit({"run_charters": {world: {**run, "count": max(0, run.get("count", 0) - extra),
                                                               "allowed_more": run.get("allowed_more", 0) + extra}}})
            self.studio.note("Robin allowed " + str(extra) + " more TAKAMA continues today", world=world)

    def _post_continue(self, world, now):
        """Write to the PM in its room, as a fresh chain of messages, and wake it."""
        run = self.run(world)
        s, pm = self.studio, self._pm(world)
        open_items = self.view(world)["open"]
        lines = ["Continue from the ledger (TAKAMA keeps this project going under Robin's run charter). Wake routine: "
                 "read your handoff and the ledger (ledger tool), open one result your handoff claims and confirm "
                 "it, then take the next item below. Mark items doing, ready or done with evidence as you go; post "
                 "to Robin only what needs an answer."]
        for item in open_items[:5]:
            lines.append("- " + item["id"] + " (" + item["status"] + "): " + item["text"])
        if len(open_items) > 5:
            lines.append("... and " + str(len(open_items) - 5) + " more in the ledger.")
        thread = s.ensure_project_room(world)
        s.book.join(thread, pm["id"])
        cause = messaging.new_id("evt")
        day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
        count = (run.get("count", 0) if run.get("day") == day else 0) + 1
        s.store.commit({"run_charters": {world: {**run, "last": now, "day": day, "count": count}}})
        s.host_line(thread, "\n".join(lines), [pm["id"]], cause=cause)
        try:
            s._reach_seat(s.agent(pm["id"]), cause=cause)
        except studio_base.ToolError as exc:
            s.note("TAKAMA's continue for " + pm["name"] + " waits in its room: " + str(exc)[:120], agent=pm["id"],
                   world=world)
        s.note("TAKAMA continued " + pm["name"] + " from the ledger (" + str(len(open_items)) + " open, continue "
               + str(count) + " today)", agent=pm["id"], world=world)
        return True

    # -- usage limits ------------------------------------------------------------------------------

    def lift_cooldowns(self, now=None):
        """Release the seats whose usage limit has lifted; their waiting messages go through."""
        now = self.clock() if now is None else now
        lifted = []
        for agent in list(self.studio.agents().values()):
            cooldown = agent.get("cooldown")
            if cooldown and cooldown.get("until", 0) <= now:
                self.studio.update(agent["id"], cooldown=None, paused=None, paused_chains=None)
                if cooldown.get("cut"):
                    self.studio.host_line(self.studio.home_thread(agent), GO_ON, [agent["id"]])
                self.studio.note(agent["name"] + ": its usage limit has lifted; it goes on", agent=agent["id"],
                                 world=agent.get("world"))
                lifted.append(agent["id"])
        return lifted
