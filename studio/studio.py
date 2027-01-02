"""The studio core: agents, the ``takama`` tools they call, and the delivery of their messages. No HTTP, no UI.

Who is calling comes from the token the host resolved, never from what an agent says. Messages grant no power.
Main reaches everyone, PMs reach Main and other PMs, workers stay in their world. ``assign`` goes down, ``report`` up.
A room wakes only whom a message addresses: @name, @everyone, the author replied to, else the lead (studio_rooms.py).
An agent record is a seat that outlives its sessions. A message wakes a resting one when ``waker`` allows it.
"""
from __future__ import annotations

import hashlib
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from agents import delivery
from agents import grants
from agents import hermes_main
from agents import resident_home
from core import messaging
from work import takes as takes_mod
from core.studio_base import (
    _attachment_lines, _now_iso, ACTIVITY_CAP, Conflict, DESK_FOLDER, HELD_BY_PM, HELD_BY_ROBIN, HOST_SENDER,
    MAX_WAKE_MINUTES, ROLES, ROBIN, SAVE_RULE, SIGNED_OUT, SKIP_RULE, STANDING, ToolError, USAGE_LIMIT)  # noqa: F401
from studio import ledger as ledger_mod
from studio.studio_reports import Reports
from studio.studio_rooms import Rooms


class Studio(Reports, Rooms):
    """All agents and what they say to each other. ``Reports`` and ``Rooms`` hold the rest of its methods."""
    def __init__(self, store, book, mailroom, deliverer, *, clock=time.monotonic, sleep=time.sleep, vault=None):
        self.store, self.book, self.mail, self.deliverer = store, book, mailroom, deliverer
        self.book.names.setdefault(ROBIN, "Robin")
        self.clock, self.sleep = clock, sleep
        self.vault = Path(vault) if vault is not None else None
        self.waiting = {}          # asker id -> peer id, while ``ask`` waits
        self.on_report = None      # host: (agent, text, files, entry)
        self.turns = {}            # seat id -> when its running turn began
        self.doing = {}            # seat id -> {"text", "at"}: its latest step
        self.kit_roots = None      # tests: {"codex": dir, "gemini": dir}
        self.replies = {}          # seat id -> replies to post for it, oldest first
        self.outcomes = {}         # seat id -> the last delivery line on the activity list
        self.takes = takes_mod.TakeBook(store, self.vault)
        self.cost_roots = None     # tests: {"claude": dir, "codex": dir}
        self.lock = threading.Lock()
        self.image_lock = threading.Lock()
        self.read_lock = threading.Lock()
        self.agent_locks = {}      # one per agent: a delivery, or its turn's end
        self.seat_locks = {}       # one per seat: a stop, or a start publishing
        self.waker = None          # host: (agent_id, by_robin, robin_entry?) -> (woke, why)
        self.after_turn = None     # host: (agent_id) -> None
        self.on_post = None        # host: (entry, text, needs_answer) -> None
        self.on_decided = None     # host: (decision record, chosen text) -> None
        self.signed_out = None     # host: (provider) -> None
        self.signed_in = None      # host: (provider) -> None
        self.usage_reset = None    # host: (agent) -> seconds until its plan resets
        if hasattr(deliverer, "hint"):
            deliverer.hint = self.thread_hint
        if hasattr(deliverer, "plan_limit"):
            deliverer.plan_limit = ledger_mod.cooldown_for
        self.book.warn = self._mirror_warning

    # -- agents ------------------------------------------------------------------------------------

    def agents(self):
        return self.store.tables.get("agents", {})

    def agent(self, agent_id):
        record = self.agents().get(agent_id)
        if record is None:
            raise ToolError("unknown agent")
        return record

    def in_turn(self, agent):
        """Whether this agent is in a turn. A brand without a terminal has its running turn only in ``turns``."""
        return bool(agent.get("busy") or agent["id"] in self.turns)

    def register(self, agent_id, *, name, role, world, provider, session=None, parent=None, cwd=None,
                 preset=None, handoff=None):
        """A seat for a new session. One registered again keeps its role preset and handoff file, not its old session state."""
        if role not in ROLES:
            raise ValueError("unknown role")
        old = self.agents().get(agent_id) or {}
        record = {"id": agent_id, "name": name, "role": role, "world": world, "provider": provider,
                  "session": session, "parent": parent, "cwd": cwd, "busy": False, "held_uncertain": False,
                  "policy": grants.POLICY,
                  "preset": preset or old.get("preset"), "handoff": handoff or old.get("handoff"),
                  "wake_cause": old.get("wake_cause"),  # the chain a woken session continues
                  "gen": old.get("gen", 0)}  # raised by every stop and brand change
        self.store.commit({"agents": {agent_id: record}})
        self.book.names[agent_id] = name
        try:
            self._seat(record)
        except OSError as exc:
            self.note(name + ": could not join the project room (" + str(exc)[:80] + ")", agent=agent_id, world=world)
        return record

    def update(self, agent_id, **changes):
        before = self.agent(agent_id)
        if "busy" in changes and bool(changes["busy"]) != bool(before.get("busy")):
            changes["busy_since"] = _now_iso() if changes["busy"] else None
            changes["idle_since"] = None if changes["busy"] else _now_iso()
        if "failed" in changes:
            changes["failed_at"] = _now_iso() if changes["failed"] else None
        record = {**before, **changes}
        self.store.commit({"agents": {agent_id: record}})
        return record

    def _reachable(self, sender, recipient):
        """Whether ``sender`` may write to ``recipient``. Workers reach Main only through their PM."""
        if recipient == ROBIN or sender["role"] == "main":
            return True
        if recipient["role"] == "main":
            return sender["role"] == "pm"
        if sender["role"] == "pm" and recipient["role"] == "pm":
            return True
        return sender["world"] == recipient["world"]

    # -- tools -------------------------------------------------------------------------------------

    def peers(self, caller):
        me = self.agent(caller)
        return [{"id": a["id"], "name": a["name"], "role": a["role"], "world": a["world"],
                 "reachable": a["session"] is not None and not (a.get("stopped") or a.get("failed")),
                 "state": "stopped" if a.get("stopped") else "failed" if a.get("failed") else "available"}
                for a in self.agents().values() if a["id"] != caller and self._reachable(me, a)]

    def post(self, caller, thread, text, *, to=None, reply_to=None, kind="message", cause=None, hop=0, extra=None, needs_answer=None):
        """An agent posts to a thread. The whole message is checked before it wakes anyone, and every post belongs to a chain
        (``cause``, ``hop``)."""
        me = self.agent(caller)
        if to is None and me["role"] == "main" and thread == self.desk_thread():
            to = [ROBIN]
        room = self.room(thread)
        if room is not None and to is None and isinstance(text, str):
            to, _ = self._room_recipients(room, caller, text, reply_to)
        for target in to or []:
            if target != ROBIN and not self._reachable(me, self.agent(target)):
                raise ToolError("cannot reach " + target + " from this world")
            if target != ROBIN and me["role"] == "main":
                self._through_pm(self.agent(target), reply_to)
        try:
            self.book.check_post(thread, caller, text, to=to, reply_to=reply_to)
        except (KeyError, PermissionError, ValueError) as exc:
            raise ToolError(str(exc))
        if cause is None:
            cause, hop = self._lineage(caller, reply_to)
        for target in to or []:
            if target != ROBIN and kind != "report":
                self._reach_seat(self.agent(target), cause=cause, hop=hop)
        try:
            entry, recipients = self.book.post(thread, caller, text, to=to, reply_to=reply_to, kind=kind,
                                               extra={**(extra or {}), "cause": cause, "hop": hop},
                                               also=self._outbox_for(caller, cause, hop, "message"))
        except (KeyError, PermissionError, ValueError) as exc:
            raise ToolError(str(exc))
        self.flush_outbox(entry["id"])
        self.note(me["name"] + " → " + self._names(recipients) + ": " + kind, agent=caller, world=me.get("world"))
        if self.on_post is not None:
            self.on_post(entry, text, needs_answer)
        return entry

    def _reach_seat(self, target, *, by_robin=False, cause=None, hop=0, robin_entry=None):
        """Make sure a message to ``target`` will be read: wake a resting seat, or tell the sender what to do instead. A wake is
        a turn on the chain, so it is reserved like one, and released when the seat does not wake."""
        if not (target.get("stopped") or target.get("failed")):
            return
        why = "has failed"
        if target.get("stopped") and not target.get("failed"):
            reserved = None
            if cause and not by_robin:
                try:
                    reserved = self.deliverer.receipts.reserve(target["id"], [{"id": messaging.new_id("evt"),
                                                                               "hop": hop, "cause": cause}])
                except delivery.LimitExceeded as exc:
                    raise ToolError(target["name"] + " is resting and its turn budget is used (" + str(exc)
                                    + "). Ask Robin with request_decision.")
                self.update(target["id"], wake_cause={"cause": cause, "hop": hop})
            woke = False
            try:
                if self.waker is not None:
                    owner = {"robin_entry": robin_entry} if robin_entry is not None else {}
                    woke, why = self.waker(target["id"], by_robin=by_robin, **owner)
                else:
                    why = "is resting and nothing here can wake it"
            finally:
                if reserved is not None:
                    self.deliverer.receipts.finish(reserved["id"], "completed" if woke else "released",
                                                   detail="wake" if woke else "the seat did not wake")
            if woke:
                return
        if by_robin:
            return
        folder = (self.store.tables.get("worlds", {}).get(target.get("world")) or {}).get("folder", "")
        handoff = (" Its continuity file is " + folder + "/TAKAMA/handoff.md.") if folder and target["role"] == "pm" else ""
        raise ToolError(target["name"] + " " + why + ". Ask Robin with request_decision, or propose a new "
                        + target["role"] + " for the same world with propose_agent, with the same write access "
                        "and a task that starts from where this one left off." + handoff)

    # -- message chains ----------------------------------------------------------------------------

    def _lineage(self, caller, reply_to):
        """``(cause, hop)`` that a post continues: the open turn's chain, else the one replied to, else the one that woke the
        seat, else a new one. The turn limits count by chain, so they bound what agents say to each other."""
        open_turns = sorted(self.deliverer.receipts.open_turns(caller), key=lambda t: t.get("reserved_at", 0))
        if open_turns and open_turns[-1].get("causes"):
            turn = open_turns[-1]
            return turn["causes"][0], turn.get("hop", 0) + 1
        if reply_to:
            parent = self.store.tables.get("thread_entries", {}).get(reply_to) or {}
            if parent.get("cause"):
                return parent["cause"], parent.get("hop", 0) + 1
        woke = (self.agents().get(caller) or {}).get("wake_cause") or {}
        if woke.get("cause"):
            return woke["cause"], int(woke.get("hop") or 0) + 1
        return messaging.new_id("evt"), 0

    # -- the outbox --------------------------------------------------------------------------------

    @staticmethod
    def _notice_id(entry_id, recipient):
        """Always the same id for an entry and recipient, so a resend is not delivered twice."""
        return "evt_" + hashlib.sha256((entry_id + ":" + recipient).encode()).hexdigest()[:40]

    def _outbox_for(self, sender, cause, hop, kind):
        """A function that gives an entry's doorbells, saved in the same commit as the entry so that none is lost. A paused room
        keeps them until ``_resume_room``."""
        def changes(entry, recipients):
            notices, facts = {}, {}
            paused = (self.room(entry["thread"]) or {}).get("paused")
            for recipient in recipients:
                if recipient in (ROBIN, HOST_SENDER):
                    continue
                item = messaging.envelope(kind, recipient, sender, body="entry " + entry["id"], thread=entry["thread"],
                                          cause=cause, hop=hop, event_id=self._notice_id(entry["id"], recipient))
                notices[item["id"]] = item
                facts[entry["id"] + ":" + recipient] = {"entry": entry["id"], "recipient": recipient,
                                                        "enqueued": _now_iso()}
            return {"room_held" if paused else "outbox": notices, "receipts": facts} if notices else {}
        return changes

    def flush_outbox(self, entry_id=None):
        """Publish waiting doorbells, all or one entry's. What fails waits for the next flush. Returns how many were sent."""
        receipts = self.deliverer.receipts
        sent = 0
        for item in receipts.unsent():
            if entry_id is not None and item.get("body") != "entry " + entry_id:
                continue
            try:
                self.mail.publish(item)
            except Exception:
                continue
            receipts.mark_sent(item["id"])
            sent += 1
        return sent

    # -- receipts ----------------------------------------------------------------------------------

    def _fact(self, entries, recipient, name):
        """Stamp a fact on receipts, once: ``enqueued`` (saved), ``queued`` (in a provider's mailbox, perhaps unseen),
        ``delivered`` (a turn carrying it started) or ``read``."""
        table = self.store.tables.get("receipts", {})
        changes = {}
        for entry_id in entries:
            key = entry_id + ":" + recipient
            record = dict(table.get(key) or {"entry": entry_id, "recipient": recipient})
            if not record.get(name):
                record[name] = _now_iso()
                changes[key] = record
        if changes:
            self.store.commit({"receipts": changes})

    def receipt(self, entry_id, recipient):
        return self.store.tables.get("receipts", {}).get(entry_id + ":" + recipient)

    # -- the owner posts ---------------------------------------------------------------------------

    def robin_post(self, thread, text, *, reply_to=None, kind="message", to=None, extra=None, attachments=None,
                 about=None, hermes_session=None):
        """The owner posts to any thread and joins it first. The doorbell is an ``answer`` from the host, the only sender the
        envelope allows for that. ``attachments`` and ``about`` are checked, stored and listed in the text."""
        self.book.join(thread, ROBIN)
        if to is None and thread == self.desk_thread():
            mains = [a["id"] for a in self.agents().values() if a["role"] == "main"]
            to = mains or None
        room = self.room(thread)
        if room is not None and to is None and isinstance(text, str):
            to, joined = self._room_recipients(room, ROBIN, text, reply_to)
            for agent_id in joined:
                self.book.join(thread, agent_id)
        extra = dict(extra or {})
        if attachments:
            extra["attachments"] = self._attachments(attachments)
        if about:
            extra["about"] = self._attachments([about])[0]
        if isinstance(text, str) and (extra.get("attachments") or extra.get("about")):
            text = text.rstrip() + _attachment_lines(extra.get("attachments") or [], extra.get("about"))
        extra = extra or None
        def notify(entry, recipients):
            changes = self._outbox_for("host", None, 0, "answer")(entry, recipients)
            if hermes_session:
                changes["hermes_reviews"] = {entry["id"]: hermes_session}
            return changes
        try:
            entry, recipients = self.book.post(thread, ROBIN, text, to=to, reply_to=reply_to, kind=kind, extra=extra,
                                               also=notify)
        except (KeyError, PermissionError, ValueError) as exc:
            raise ToolError(str(exc))
        record = self.book.thread(thread) or {}
        self.flush_outbox(entry["id"])
        self.note("Robin → " + self._names(recipients) + ": " + kind, agent=None, world=record.get("world"))
        for recipient in recipients:
            if recipient != ROBIN and recipient in self.agents():
                self._reach_seat(self.agent(recipient), by_robin=True, robin_entry=entry["id"])
        return {**entry, "text": text, "from_name": "Robin"}

    def _names(self, agent_ids):
        return ", ".join(self.book.names.get(a, a) for a in agent_ids) if agent_ids else "?"

    # -- messages between steps --------------------------------------------------------------------

    INBOX_CHARS = 4000  # characters one step may add to a seat's context

    def inbox(self, caller):
        """Messages ``caller`` has not read yet, from all its threads, oldest first. The step hook hands them to a working seat;
        what this returns counts as read."""
        consumed = self.store.tables.get("consumed", {})
        threads = [t for t in list(self.store.tables.get("threads", {}).values())
                   if caller in t["participants"] and not t.get("paused")]
        waiting = sorted((e for t in threads for e in self.book.entries(t["id"])
                          if caller in (e.get("to") or []) and e.get("from") != caller
                          and not consumed.get(caller + ":" + e["id"])),
                         key=lambda e: (e.get("at") or "", e.get("seq") or 0))
        out, used = [], 0
        for entry in waiting:
            text = entry.get("text")
            if text is None:
                text = self.book.texts(entry["thread"]).get(entry["id"], "")
            if out and used + len(text) > self.INBOX_CHARS:
                break
            used += len(text)
            out.append({"id": entry["id"], "thread": entry["thread"], "from": entry["from"],
                        "from_name": self.book.names.get(entry["from"], entry["from"]), "at": entry.get("at"),
                        "reply_to": entry.get("reply_to"), "text": text[:self.INBOX_CHARS]})
        if out:
            ids = [e["id"] for e in out]
            self._fact(ids, caller, "read")
            self.store.commit({"consumed": {caller + ":" + entry_id: True for entry_id in ids}})
        return {"messages": out, "more": len(waiting) - len(out)}

    # -- wake-ups and host lines -------------------------------------------------------------------

    def wake_me(self, caller, minutes, note):
        """A seat schedules its own next turn: TAKAMA posts ``note`` in its home conversation after ``minutes``. A new wake-up
        replaces the old and continues the caller's chain, so the turn limits apply."""
        me = self.agent(caller)
        try:
            minutes = float(minutes)
        except (TypeError, ValueError):
            raise ToolError("minutes must be a number")
        if not 1 <= minutes <= MAX_WAKE_MINUTES:
            raise ToolError("minutes must be from 1 to " + str(MAX_WAKE_MINUTES))
        note = " ".join(str(note or "").split())
        if not 3 <= len(note) <= 300:
            raise ToolError("the note is 3-300 characters: what to check when you wake")
        cause, hop = self._lineage(caller, None)
        due = time.time() + minutes * 60
        self.store.commit({"timers": {caller: {"agent": caller, "due": due, "minutes": minutes, "note": note,
                                               "cause": cause, "hop": hop, "set_at": _now_iso()}}})
        self.note(me["name"] + " set a wake-up in " + str(int(round(minutes))) + " min: " + note[:80],
                  agent=caller, world=me.get("world"))
        return {"wakes_at": datetime.fromtimestamp(due, timezone.utc).isoformat()}

    def _chain_spent(self, cause, hop):
        """Why the turn limits stop this chain here, or None."""
        limits = self.deliverer.receipts.limits
        if hop > limits.max_hop:
            return "hop depth " + str(limits.max_hop) + " reached"
        if cause and self.store.tables.get("chains", {}).get(cause, {}).get("turns", 0) >= limits.chain_turns:
            return str(limits.chain_turns) + " turns on this chain reached"
        return None

    def host_note(self, agent, text, *, cause=None, hop=0):
        """A TAKAMA line for a worker and its PM, in their thread."""
        parent = self.agent(agent["parent"])
        return self.host_line(self._pair_thread(agent, parent), text, [agent["id"], parent["id"]], cause=cause, hop=hop)

    def host_joins(self, thread):
        """TAKAMA joins ``thread``, which it must before it writes there."""
        self.book.join(thread, HOST_SENDER)
        self.book.names.setdefault(HOST_SENDER, "TAKAMA")

    def host_line(self, thread, text, to, *, cause=None, hop=0):
        """A TAKAMA line in ``thread`` for those of these seats that are in it. It wakes nobody who rests."""
        self.host_joins(thread)
        members = (self.book.thread(thread) or {}).get("participants") or []
        entry, _ = self.book.post(thread, HOST_SENDER, text, to=[r for r in to if r in members],
                                  extra={"cause": cause, "hop": hop} if cause else None,
                                  also=self._outbox_for("host", cause, hop, "answer"))
        self.flush_outbox(entry["id"])
        return entry

    def home_thread(self, agent):
        """Main's desk, or the seat's project room."""
        return self.desk_thread() if agent["role"] == "main" else self.ensure_project_room(agent.get("world"))

    def fire_timers(self, now=None):
        """Post every wake-up that is due. One whose chain is spent pauses its seat for the owner. Returns how many were due."""
        now = time.time() if now is None else now
        due = [t for t in self.store.tables.get("timers", {}).values() if t and t["due"] <= now]
        for timer in due:
            self.store.commit({"timers": {timer["agent"]: None}})
            agent = self.agents().get(timer["agent"])
            if agent is None or agent.get("failed"):
                continue
            thread = self.home_thread(agent)
            if thread is None:
                continue
            self.book.join(thread, agent["id"])
            cause, hop = timer.get("cause"), int(timer.get("hop") or 0)
            why = self._chain_spent(cause, hop)
            if why:
                self.note(agent["name"] + "'s wake-up did not fire: " + why + ". Release it on the page to let it go on.",
                          agent=agent["id"], world=agent.get("world"))
                self.update(agent["id"], paused="loop limit: " + why[:150], paused_chains=[cause] if cause else [])
                continue
            text = ("Your wake-up, set " + str(int(round(timer["minutes"]))) + " min ago: " + timer["note"]
                    + "\nContinue from your handoff file, the project's ledger (ledger tool) and your task.")
            self.host_line(thread, text, [agent["id"]], cause=cause, hop=hop)
            try:
                self._reach_seat(self.agent(agent["id"]), cause=cause, hop=hop)
            except ToolError as exc:
                self.note(agent["name"] + "'s wake-up is waiting in its conversation: " + str(exc)[:120],
                          agent=agent["id"], world=agent.get("world"))
        return len(due)

    def step(self, caller, text):
        """A seat's step hook says what it is doing; the page shows it as a live line."""
        if isinstance(text, str) and text.strip():
            self.doing[caller] = {"text": " ".join(text.split())[:120], "at": _now_iso()}

    # -- reading and asking ------------------------------------------------------------------------

    def read(self, caller, thread, *, since=None, history=False):
        """Read after this seat's cursor. A first read gives the last 12 entries, not the whole thread."""
        with self.read_lock:
            key = caller + ":" + thread
            mark = self.store.tables.get("read_markers", {}).get(key) or {}
            after = since if since is not None else None if history else mark.get("id")
            try:
                entries = self.book.read(thread, since=after, reader=caller)
            except (KeyError, PermissionError) as exc:
                raise ToolError(str(exc))
            if after is None and not history:
                entries = entries[-12:]
            changes = {}
            if entries and entries[-1]["seq"] > mark.get("seq", 0):
                changes["read_markers"] = {key: {"id": entries[-1]["id"], "seq": entries[-1]["seq"]}}
            mine = [e["id"] for e in entries if caller in (e.get("to") or [])]
            if mine:
                self._fact(mine, caller, "read")
                changes["consumed"] = {caller + ":" + entry_id: True for entry_id in mine}
            if changes:
                self.store.commit(changes)
            return entries

    def ask(self, caller, peer, question, *, timeout=300.0, poll=0.5):
        """Ask a peer and wait for the reply inside this turn. The reply counts as read, so its doorbell wakes nobody. Refused
        while that peer waits on the caller."""
        me, other = self.agent(caller), self.agent(peer)
        if not self._reachable(me, other):
            raise ToolError("cannot reach " + peer + " from this world")
        with self.lock:
            if self.waiting.get(peer) == caller:
                raise ToolError(other["name"] + " is waiting on your answer; reply to their question first "
                                "with post(thread, text, reply_to=<their message id>)")
            self.waiting[caller] = peer
        try:
            thread = self._pair_thread(me, other)
            question_entry = self.post(caller, thread, question, to=[peer], needs_answer=True)
            deadline = self.clock() + timeout
            while self.clock() < deadline:
                replies = self.book.replies_to(question_entry["id"])
                if replies:
                    reply = self.book.read(thread, reader=caller)
                    text = next(i["text"] for i in reply if i["id"] == replies[0]["id"])
                    self.store.commit({"consumed": {caller + ":" + replies[0]["id"]: True}})
                    return {"answered": True, "from": other["name"], "text": text, "thread": thread,
                            "question": question_entry["id"]}
                self.sleep(poll)
            return {"answered": False, "thread": thread, "question": question_entry["id"],
                    "text": other["name"] + " has not answered yet. The reply will arrive in thread "
                            + thread + "; tell Robin you are waiting, or continue other work."}
        finally:
            with self.lock:
                self.waiting.pop(caller, None)

    # -- threads -----------------------------------------------------------------------------------

    def desk_thread(self):
        return self.store.tables.get("settings", {}).get("desk_thread")

    def set_desk(self, thread_id):
        self.store.commit({"settings": {"desk_thread": thread_id}})

    def _pair_thread(self, a, b):
        """The thread of two agents, made the first time."""
        key = "::".join(sorted((a["id"], b["id"])))
        existing = self.store.tables.get("pair_threads", {}).get(key)
        if existing:
            return existing
        folder = self.store.tables.get("worlds", {}).get(a["world"] if a["role"] != "main" else b["world"], {}).get("folder")
        if folder is None:
            raise ToolError("world has no project folder")
        record = self.book.open(a["world"], folder, a["name"] + " and " + b["name"], [a["id"], b["id"], ROBIN])
        self.store.commit({"pair_threads": {key: record["id"]}})
        return record["id"]

    # -- the activity line -------------------------------------------------------------------------

    def note(self, text, *, agent=None, world=None, op=None):
        """Add one line of activity, keeping the latest ACTIVITY_CAP. ``op`` is a file change the owner can undo from it."""
        seq = self.store.tables.get("settings", {}).get("activity_seq", 0) + 1
        entry_id = "act_" + str(seq)
        record = {"id": entry_id, "at": _now_iso(), "agent": agent, "world": world, "text": text}
        if op is not None:
            record["op"] = op
        changes = {"settings": {"activity_seq": seq}, "activity": {entry_id: record}}
        if seq > ACTIVITY_CAP:
            changes["activity"]["act_" + str(seq - ACTIVITY_CAP)] = None
        self.store.commit(changes)

    # -- delivery ----------------------------------------------------------------------------------

    def lifecycle(self, agent_id):
        """The seat's start and stop lock. It is not the delivery lock, so Stop never waits for a running turn."""
        with self.lock:
            return self.seat_locks.setdefault(agent_id, threading.Lock())

    def _agent_lock(self, agent_id):
        """The agent's delivery lock."""
        with self.lock:
            return self.agent_locks.setdefault(agent_id, threading.Lock())

    def pump(self, agent_id):
        """Move waiting mail for one agent into its session. Returns the outcome or None. The agent's lock is held throughout, so
        a turn-end signal waits for the receipt."""
        with self._agent_lock(agent_id):
            outcome = self._pump(agent_id)
        if outcome is None:
            return None
        try:
            self._note_outcome(agent_id, outcome)
        except Exception:
            pass
        if outcome.action == "turn" and self.deliverer.providers[self.agent(agent_id)["provider"]].synchronous:
            self.turn_ended(agent_id)
        return outcome

    def _note_outcome(self, agent_id, outcome):
        """One activity line for each real change."""
        agent = self.agent(agent_id)
        if outcome.reason == delivery.HOLD_PLAN:
            return  # said when the wait began
        if outcome.action == "turn" and outcome.reason:
            text = agent["name"] + ": TAKAMA ended its turn, " + outcome.reason
        elif outcome.action == "turn":
            text = agent["name"] + ": turn started"
        elif outcome.action == "queued-live":
            text = agent["name"] + ": queued live (" + str(outcome.reason) + ")"
        else:
            text = agent["name"] + ": held (" + str(outcome.reason) + ")"
        if outcome.action == "held" and self.outcomes.get(agent_id) == text:
            return
        self.outcomes[agent_id] = text
        self.note(text, agent=agent_id, world=agent.get("world"))

    @staticmethod
    def _entry_of(item):
        """The id of the entry a doorbell announces."""
        return item.envelope.get("body", "").replace("entry ", "", 1)

    def _pump(self, agent_id):
        """The delivery, under the agent's lock. A stopped, failed, paused or asking agent is never woken; its mail waits."""
        agent = self.agent(agent_id)
        if agent["session"] is None or agent.get("stopped") or agent.get("failed") or agent.get("paused"):
            return None
        with self.lock:
            if agent_id in self.waiting:
                return None
        deliveries = self.mail.take(agent_id)
        if not deliveries:
            return None
        # Leave out what was read or carried already
        consumed = self.store.tables.get("consumed", {})
        fresh, done = [], []
        for d in deliveries:
            seen = (consumed.get(agent_id + ":" + self._entry_of(d))
                    or self.deliverer.receipts.for_event(d.envelope["id"], agent_id) is not None)
            (done if seen else fresh).append(d)
        self.mail.ack(done)
        fresh = self._room_now(agent_id, fresh)
        if agent["role"] == "main" and fresh:
            fresh = hermes_main.select_mail(self, agent, fresh)
        if not fresh:
            return None
        provider = self.deliverer.providers.get(agent["provider"])
        if getattr(provider, "synchronous", False):
            self.turns[agent_id] = _now_iso()
        try:
            outcome = self.deliverer.deliver(agent, [d.envelope for d in fresh], cwd=agent["cwd"])
        finally:
            self.turns.pop(agent_id, None)
        take = getattr(provider, "take_reply", None)
        if take is not None and outcome.action == "turn":
            # Take its reply now, with this turn's chain
            text = take(agent["session"])
            if text is not None:
                turn = outcome.turn or {}
                self.replies.setdefault(agent_id, []).append({
                    "text": text, "cause": (turn.get("causes") or [None])[0], "hop": int(turn.get("hop") or 0) + 1})
        if outcome.action == "held":
            self.mail.hold(fresh)
            if outcome.reason == "uncertain" and outcome.turn:
                self.update(agent_id, held_uncertain=True)
            elif outcome.reason == delivery.HOLD_PLAN:
                self.wait_for_plan(agent_id, outcome.turn["detail"])
            elif str(outcome.reason).startswith(delivery.HOLD_LIMIT):
                # Over its limits: paused until the owner decides
                chains = sorted({d.envelope.get("cause") for d in fresh if d.envelope.get("cause")})
                self.update(agent_id, paused=str(outcome.reason)[:200], paused_chains=chains)
        else:
            self.mail.ack(fresh)
            self._fact([self._entry_of(d) for d in fresh], agent_id, "delivered" if outcome.action == "turn" else "queued")
            if outcome.action == "turn":
                changes = {"busy": True, "cut": outcome.reason}
                woke_as = (outcome.turn or {}).get("provider_turn")
                if getattr(provider, "adopts_session", False) and woke_as and woke_as != agent["session"]:
                    changes["session"] = woke_as
                    changes["generation"] = agent.get("generation", 0) + 1
                    self.note(agent["name"] + ": session continues as " + woke_as, agent=agent_id,
                              world=agent.get("world"))
                self.update(agent_id, **changes)
        return outcome

    def _room_now(self, agent_id, deliveries):
        """The doorbells that still hold. A paused room's wait for its resume, under a new id because the bus drops one it saw
        within the hour; one for somebody who left the room is dropped."""
        keep, parked, dropped = [], {}, []
        for d in deliveries:
            record = self.book.thread(d.envelope.get("thread")) if d.envelope.get("thread") else None
            if record and record.get("room"):
                if agent_id not in record["participants"]:
                    dropped.append(d)
                    continue
                if record.get("paused"):
                    again = messaging.new_id("evt")
                    parked[again] = {**d.envelope, "id": again}
                    dropped.append(d)
                    continue
            keep.append(d)
        if parked:
            self.store.commit({"room_held": parked})
        self.mail.ack(dropped)
        return keep

    def brand_says(self, provider, error=None):
        """Tell the host that a brand's sign-in ran out, when its own error says so, or that it works again."""
        hook = self.signed_out if error else self.signed_in
        if hook is None or not provider or (error and not SIGNED_OUT.search(str(error))):
            return
        try:
            hook(provider)
        except Exception:
            pass

    def plan_wait(self, agent_id, error):
        """Seconds until the usage limit named in ``error`` lifts, by the plan's own figures when they are known.
        None for any other error."""
        wait = ledger_mod.cooldown_for(error) if error else None
        if wait and self.usage_reset is not None:
            try:
                hint = self.usage_reset(self.agent(agent_id))
            except Exception:
                hint = None
            if hint:
                wait = max(ledger_mod.COOLDOWN_MIN, min(ledger_mod.COOLDOWN_MAX, hint))
        return wait

    def wait_for_plan(self, agent_id, error, *, resting=False, cut=False, **changes):
        """Hold a seat until its usage limit lifts (``ledger.Keeper.lift_cooldowns``). ``resting`` is one that has no session
        yet, ``cut`` one that is asked to go on with the turn the limit ended: all but Hotaru, who keeps his own hours.
        False when the error is no usage limit."""
        wait = self.plan_wait(agent_id, error)
        if not wait:
            return False
        until = time.time() + wait
        lifts = datetime.fromtimestamp(until).strftime("%H:%M")
        held = {} if resting else {"paused": USAGE_LIMIT + lifts, "paused_chains": []}
        agent = self.update(agent_id, cooldown={"until": until, "reason": str(error)[:200], "cut": cut}, **held, **changes)
        try:
            self.note((agent["name"] + ": " + agent["provider"] + " usage limit; it waits until " + lifts + " and goes on")[:160],
                      agent=agent_id, world=agent.get("world"))
        except Exception:
            pass
        return True

    def turn_ended(self, agent_id, *, ok=True, error=None):
        """The provider finished a turn. Its ``error`` fails the agent until the owner restarts it, except a usage limit, which
        pauses the seat until the limit lifts."""
        with self._agent_lock(agent_id):
            agent = self.agent(agent_id)
            for turn in self.deliverer.receipts.open_turns(agent_id):
                self.deliverer.turn_ended(turn["id"], ok=ok, detail=error)
            changes = {"busy": False, "held_uncertain": agent["held_uncertain"] or not ok}
            if error and self.wait_for_plan(agent_id, error, cut=not resident_home.is_resident(agent), **changes):
                return self.agent(agent_id)
            if error:
                changes["failed"] = error
            result = self.update(agent_id, **changes)
        if error or ok:
            self.brand_says(result.get("provider"), error)
        try:
            if error:
                self.note((result["name"] + ": " + result["provider"] + " error: " + error)[:120],
                          agent=agent_id, world=result.get("world"))
                return result
            self.note(result["name"] + ": turn ended" + ("" if ok else " (uncertain)"),
                     agent=agent_id, world=result.get("world"))
        except Exception:
            pass
        if ok and self.after_turn is not None:
            threading.Thread(target=self.after_turn, args=(agent_id,), name="takama-after-turn", daemon=True).start()
        return result

    def close_cut_turns(self, agent_id, before):
        """Close the turns an earlier host left open at ``before`` (Unix), or their seat would hold messages for ever. Messages the
        agent had not read come again. One without tools got their text, so it is held for the owner. Returns how many."""
        with self._agent_lock(agent_id):
            agent, receipts = self.agent(agent_id), self.deliverer.receipts
            provider = self.deliverer.providers.get(agent["provider"])
            ours = getattr(provider, "synchronous", False)  # its turns run inside the host and ended with it
            cut = [t for t in receipts.open_turns(agent_id) if (t.get("reserved_at") or 0) < before
                   and (ours or t["status"] == "reserved") and t.get("provider_turn") != "queue:" + str(agent.get("session"))]
            if not cut:
                return 0
            mine = agent_id + ":"
            read = {self._notice_id(key[len(mine):], agent_id) for key in self.store.tables.get("consumed", {}) if key.startswith(mine)}
            blind = hasattr(provider, "take_reply")
            for turn in cut:
                receipts.finish(turn["id"], "uncertain" if blind else "completed" if set(turn["events"]) <= read else "released",
                                detail="TAKAMA closed during this turn")
            if blind:
                self.update(agent_id, held_uncertain=True)
        self.note(agent["name"] + ": TAKAMA had closed during its turn" + ("; held until Robin checks it" if blind else ""),
                  agent=agent_id, world=agent.get("world"))
        return len(cut)

    def release(self, agent_id):
        """The owner clears a hold, with new headroom when the turn limits caused it."""
        agent = self.agent(agent_id)
        if agent.get("paused"):
            self.deliverer.receipts.grant_headroom(agent_id, agent.get("paused_chains") or [])
        result = self.update(agent_id, held_uncertain=False, paused=None, paused_chains=None)
        self.note(result["name"] + ": released by Robin", agent=agent_id, world=result.get("world"))
        return result
