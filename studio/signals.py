"""Host signals: cards that tell the owner when a long run goes wrong. They never go to a PM as a message.

Kinds: ``stall`` (nothing moved), ``loop`` (an item sent back again and again), ``budget`` (today's continues are used),
``drift`` (the ledger grew by half), ``deadline`` (the run ended with work open), ``usage`` (the plan nears its limit).
One card per project and kind, raised once per episode, its ``basis``. When the cause clears, TAKAMA settles the card.
"""

import threading
from datetime import datetime, timezone

from core import studio_base
import usage as usage_mod

STALL_MINUTES = 60
LOOP_REOPENS = 3
DRIFT_SHARE = 0.5
DRIFT_MIN = 5
MORE_CONTINUES = 12
SLOWED_PER_DAY = 12
PLAN = "plan"  # the usage signal's key, for the whole plan
TICK_EVERY = 60.0

CONTINUE_NOW = "Continue it now"
STOP_RUN = "Stop the run"
LEAVE_IT = "Leave it"
KEEP_GOING = "Keep going"
DROP_ITEM = "Drop that item"
ALLOW_MORE = "Allow " + str(MORE_CONTINUES) + " more today"
WAIT = "Wait for tomorrow"
RUN_AGAIN = "Run it again"
LET_END = "Let it end"
SLOW_ALL = "Slow every run to " + str(SLOWED_PER_DAY) + " continues a day"
STOP_ALL = "Stop every run"
OPTIONS = {"stall": [CONTINUE_NOW, STOP_RUN, LEAVE_IT],
           "loop": [KEEP_GOING, DROP_ITEM, STOP_RUN],
           "budget": [ALLOW_MORE, WAIT],
           "drift": [KEEP_GOING, STOP_RUN],
           "deadline": [RUN_AGAIN, LET_END],
           "usage": [SLOW_ALL, STOP_ALL, LEAVE_IT]}
ACTIVE = ("open", "doing", "ready")


def _minutes(seconds):
    minutes = int(seconds // 60)
    return str(minutes) + " min" if minutes < 90 else str(minutes // 60) + " h " + str(minutes % 60).zfill(2) + " min"


class Signals:
    """The host's signals (``Host.signals``)."""

    def __init__(self, host, *, clock=None):
        self.host = host
        self.studio = host.studio
        self.keeper = host.keeper
        self.clock = clock or (lambda: self.keeper.clock())  # the clock that stamps runs and items
        self.lock = threading.RLock()
        self._ticked = 0.0

    def _table(self):
        return self.studio.store.tables.get("signals", {})

    def _name(self, world):
        return (self.studio.store.tables.get("worlds", {}).get(world) or {}).get("name") or world

    # -- finding -----------------------------------------------------------------------------------

    def findings(self, world, now):
        """``{kind: (basis, text, extra)}`` for the signals this project shows now."""
        keeper, found = self.keeper, {}
        run = keeper.run(world)
        if not run or run.get("stopped"):
            return found
        items = list((keeper._book(world).get("items") or {}).values())
        active = [i for i in items if i["status"] in ACTIVE]
        name = self._name(world)
        if run["until"] <= now:
            if active:
                found["deadline"] = (run["until"], name + "'s run ended with " + str(len(active)) + " ledger items "
                                     "still open. Run it again for " + str(int(round(run["hours"]))) + " h?", {})
            return found
        if not active:
            return found
        why = keeper.why_not(world, now)
        started = run.get("set") or studio_base.unix(run.get("set_at")) or 0
        moved = max([i.get("updated") or 0 for i in items] + [started])
        quiet = now - moved
        if quiet >= STALL_MINUTES * 60 and why not in ("its PM is held for Robin", "its PM is waiting for a usage limit "
                                                       "to lift", "Robin stopped its PM",
                                                       "the project has no PM", "the project is closed"):
            pm = keeper._pm(world)
            found["stall"] = (moved, name + " has stalled: its ledger has not moved for " + _minutes(quiet) + " while "
                              "its run is on (" + str(len(active)) + " open" + (", " + pm["name"] + " "
                              + ("working" if pm.get("busy") else "idle") if pm else "") + "). What now?", {})
        for item in active:
            if item.get("reopened", 0) >= LOOP_REOPENS:
                found["loop"] = ((item["id"], item["reopened"]), name + " may be going round in circles: "
                                 + item["id"] + " (" + item["text"][:120] + ") was sent back from ready "
                                 + str(item["reopened"]) + " times. What now?", {"item": item["id"]})
                break
        day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
        if run.get("day") == day and run.get("count", 0) >= keeper.per_day():
            found["budget"] = ((day, run.get("allowed_more", 0)), name + " used all " + str(keeper.per_day()) + " of today's TAKAMA continues "
                               "with " + str(len(active)) + " items still open.", {})
        if run.get("next_at_start"):
            before = [i for i in items if i["n"] < run["next_at_start"]]
        else:
            before = [i for i in items if (studio_base.unix(i.get("created_at")) or 0) <= (studio_base.unix(run.get("set_at")) or 0)]
        added = len(items) - len(before)
        if added >= max(DRIFT_MIN, DRIFT_SHARE * len(before)):
            found["drift"] = (run["set_at"], name + "'s ledger grew from " + str(len(before)) + " to " + str(len(items))
                              + " items since its run started: the work may be drifting from the brief. Keep going?",
                              {})
        return found

    # -- cards -------------------------------------------------------------------------------------

    def tick(self, now=None, *, force=False):
        """From the host's loop: raise new signals, settle cleared ones. Returns the keys raised."""
        now = self.clock() if now is None else now
        if not force and now - self._ticked < TICK_EVERY:
            return []
        self._ticked = now
        raised = []
        try:
            raised += self._plan(now)
        except Exception as exc:
            self.studio.note("TAKAMA's plan usage check failed: " + type(exc).__name__ + ": " + str(exc)[:120])
        for world in list(self.studio.store.tables.get("run_charters", {})):
            try:
                found = self.findings(world, now)
                raised += self._raise(world, found, now)
                self._settle(world, found)
            except Exception as exc:
                self.studio.note("TAKAMA's signal check failed: " + type(exc).__name__ + ": " + str(exc)[:120],
                                 world=world)
        return raised

    def _plan(self, now):
        """The usage signal: one card when the plan passes SLOW_AT of its weekly limit, settled at the reset."""
        usage = getattr(self.host, "usage", None)
        weekly = usage.weekly("claude", now) if usage is not None else None
        found = {}
        if weekly and weekly["used"] >= usage_mod.SLOW_AT:
            found["usage"] = (weekly.get("resets_at"), "The Claude plan has used " + str(int(weekly["used"]))
                              + "% of its weekly limit" + (" (it resets " + usage_mod._clock(weekly["resets_at"]) + ")"
                                                           if weekly.get("resets_at") else "")
                              + ". TAKAMA holds its own continues at " + str(int(usage_mod.HOLD_AT)) + "%. Slow the runs "
                              "down until then?", {})
        raised = self._raise(PLAN, found, now)
        record = self._table().get(PLAN + ":usage")
        if record and not found and record.get("card") and not record.get("answer"):
            self._settle_card(record, "the weekly limit reset")
        if record and not found and self.studio.store.tables.get("settings", {}).get("continues_per_day"):
            self.studio.store.commit({"settings": {"continues_per_day": None}})
            self.studio.note("The Claude plan's weekly limit reset: TAKAMA's runs are back to their normal pace")
        return raised

    def _raise(self, world, found, now):
        """Put a card up for each finding that is a new episode. Returns the keys raised."""
        raised = []
        for kind, (basis, text, extra) in found.items():
            key = world + ":" + kind
            with self.lock:
                old = self._table().get(key)
                if old and old.get("basis") == _plain(basis):
                    continue
                if old and old.get("card") and not old.get("answer"):
                    self._settle_card(old, "replaced by a newer " + kind + " signal")
                card = self._card(world, kind, text)
                self.studio.store.commit({"signals": {key: {"world": world, "kind": kind, "basis": _plain(basis),
                                                            "card": card, "raised": now, "text": text,
                                                            "answer": None, **extra}}})
            self.studio.note("TAKAMA raised a " + kind + " signal for Robin", world=None if world == PLAN else world)
            raised.append(key)
        return raised

    def _card(self, world, kind, text):
        """The card's entry in Main's thread, or in the project's room while there is no Main."""
        s = self.studio
        thread = s.desk_thread() or (s.ensure_project_room(world) if world != PLAN else None)
        if not thread:
            return None
        s.host_joins(thread)
        entry, _ = s.book.post(thread, studio_base.HOST_SENDER, text, to=[studio_base.ROBIN], kind="decision",
                               extra={"options": OPTIONS[kind], "signal": {"world": world, "kind": kind}})
        return entry["id"]

    def _settle(self, world, found):
        """Settle the cards whose cause cleared. Drift is the owner's to settle while the run is on."""
        run = self.keeper.run(world) or {}
        on = self.keeper.running(world)
        for record in list(self._table().values()):
            if not record or record["world"] != world or record.get("answer") or not record.get("card"):
                continue
            if record["kind"] in found or (record["kind"] == "drift" and on):
                continue
            if record["kind"] == "deadline":
                why = "the run was set again" if on else "the run was stopped"
            elif not on:
                why = "the run is no longer on" if run.get("stopped") or not run else "the run ended"
            else:
                why = {"stall": "the ledger moved again", "loop": "that item moved on",
                       "budget": "more continues are allowed now"}.get(record["kind"], "it cleared")
            self._settle_card(record, why)

    def _settle_card(self, record, why):
        s = self.studio
        entry = s.store.tables.get("thread_entries", {}).get(record["card"])
        key = record["world"] + ":" + record["kind"]
        s.store.commit({"signals": {key: {**record, "answer": "settled: " + why}}})
        if entry and not s.book.replies_to(entry["id"]):
            s.book.post(entry["thread"], studio_base.HOST_SENDER, "Settled: " + why + ".", to=[], reply_to=entry["id"])

    # -- the owner's answer ------------------------------------------------------------------------

    def decided(self, card, text):
        """The owner answered a signal card. Only the host's current card for that signal counts."""
        signal = card.get("signal") or {}
        key = str(signal.get("world")) + ":" + str(signal.get("kind"))
        with self.lock:
            record = self._table().get(key)
            if card.get("from") != studio_base.HOST_SENDER or not record or record.get("card") != card.get("id") \
                    or record.get("answer"):
                return
            self.studio.store.commit({"signals": {key: {**record, "answer": text}}})
        world, keeper = record["world"], self.keeper
        if text == SLOW_ALL:
            self.studio.store.commit({"settings": {"continues_per_day": SLOWED_PER_DAY}})
            self.studio.note("Robin slowed every run to " + str(SLOWED_PER_DAY) + " TAKAMA continues a day until the "
                             "Claude plan's weekly limit resets")
        elif text == STOP_ALL:
            for run_world in list(self.studio.store.tables.get("run_charters", {})):
                if keeper.running(run_world):
                    keeper.stop_run(run_world, by="Robin")
        elif text == STOP_RUN:
            keeper.stop_run(world, by="Robin")
        elif text == CONTINUE_NOW:
            keeper.continue_now(world)
        elif text == ALLOW_MORE:
            keeper.allow_more(world, MORE_CONTINUES)
        elif text == RUN_AGAIN:
            run = keeper.run(world) or {}
            try:
                keeper.set_run(world, min(run.get("hours") or 4, 24), by="Robin")
            except studio_base.ToolError as exc:
                self.studio.note("The run could not start again: " + str(exc), world=world)
        elif text == DROP_ITEM and record.get("item"):
            try:
                keeper.update(world, record["item"], status="dropped", note="Robin dropped it on a loop signal",
                              by="Robin", role="robin")
            except studio_base.ToolError as exc:
                self.studio.note("Could not drop " + record["item"] + ": " + str(exc), world=world)


def _plain(basis):
    """A basis as stored, since JSON has no tuples."""
    return list(basis) if isinstance(basis, tuple) else basis
