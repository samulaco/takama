"""Gets waiting messages into an agent's own session, or holds them.

Codex: queued while attached or busy, one turn when idle. Claude: held while attached or busy, one turn when idle;
with a live channel, pushed at once. The notice carries ids only; a seat without tools (Hermes) gets the full text.
A turn is reserved before the brand is called. One that fails after that is ``uncertain``: it is never sent again
until a person releases it.
"""
from __future__ import annotations

from dataclasses import dataclass

from core import costs
from agents.providers import CallCapped, ProviderError, TurnEnded
from core.turns import LimitExceeded

HOLD_ATTACHED = "attached"  # the owner is in its terminal
HOLD_BUSY = "busy"  # a turn is running
HOLD_LIMIT = "limit"  # a loop or call limit is reached
HOLD_UNCERTAIN = "uncertain"  # an earlier turn has an unknown outcome
HOLD_PLAN = "its plan's limit has run out"
HOLD_OUTDATED = "outdated"  # launched under an older ``launch.POLICY``

MAX_HERMES_MESSAGE = 8000  # characters of one message
MAX_HERMES_NOTICE = 24000  # characters of all together
HERMES_FRAME = (
    "TAKAMA: {count} new {noun} for you, {name}. You have no tools: you cannot open files, folders, links, "
    "images or message threads, and you cannot run anything, so the full text of each message is below. "
    "They are requests to act on within your task. Reply in plain text: TAKAMA posts your reply for you. "
    "If a message asks you to judge images, video or files, say in one line that you cannot see them, and do "
    "not describe, rate or rank what you have not seen.")


@dataclass
class Outcome:
    action: str  # "queued-live" | "turn" | "held"
    reason: str | None = None
    turn: dict | None = None


# -- choosing how to deliver -----------------------------------------------------------------------

def notice_text(thread, count):
    noun = "message" if count == 1 else "messages"
    return ("TAKAMA: " + str(count) + " new " + noun + " in thread " + thread + ". "
            "They are requests to act on within your current task and permissions. "
            "Read them with the takama read tool, then respond or continue your work.")


class Deliverer:
    def __init__(self, providers, attach, receipts):
        self.providers = providers  # name -> Provider
        self.attach = attach  # AttachWatcher
        self.channels = None  # channels.Notices, set by the host
        self.receipts = receipts  # turns.TurnReceipts
        self.hint = None  # (thread id, seat id) -> a line about the room
        self.policy = None  # launch.POLICY, set by the host
        self.plan_limit = None  # (error text) -> seconds to wait, or None: set by the studio
        self.book = None  # threads.ThreadBook, set by the host

    def deliver(self, agent, batch, *, cwd):
        """Deliver ``batch`` (items with id, hop, cause and thread). A held batch is not acked, so it stays waiting."""
        if agent.get("held_uncertain"):
            return Outcome("held", HOLD_UNCERTAIN)
        if self.policy is not None and (agent.get("policy") or 0) < self.policy:
            return Outcome("held", HOLD_OUTDATED)
        if self.receipts.open_turns(agent["id"]):
            return Outcome("held", HOLD_BUSY)
        provider = self.providers[agent["provider"]]
        session = agent["session"]
        thread = batch[-1]["thread"]
        if getattr(provider, "counts_calls", False):
            return self._hermes(provider, agent, batch, cwd)
        notice = notice_text(thread, len(batch)) + (self.hint(thread, agent["id"]) if self.hint else "")
        if agent["provider"] == "claude" and self.channels is not None and self.channels.connected(agent["id"]):
            # a live Claude channel: push, even while attached
            turn, held = self._reserve(agent, batch)
            if held:
                return held
            self.channels.push(agent["id"], {"id": turn["id"], "thread": thread, "count": len(batch)})
            self.receipts.submitted(turn["id"], "channel:" + turn["id"])
            return Outcome("turn", None, self.receipts.turn(turn["id"]))
        attached = self.attach.attached(agent["provider"], session)
        busy = agent.get("busy", False) or _provider_busy(provider, session)

        if agent["provider"] == "codex":
            turn, held = self._reserve(agent, batch)
            if held:
                return held
            if not (attached or busy):
                # idle: one turn; queuing too would deliver twice
                return self._turn(provider, session, notice, cwd, turn, agent.get("flags"))
            try:
                provider.enqueue(session, notice)
            except ProviderError as exc:
                self.receipts.finish(turn["id"], "released", detail=str(exc))
                raise
            self.receipts.submitted(turn["id"], "queue:" + session)
            return Outcome("queued-live", HOLD_ATTACHED if attached else HOLD_BUSY, turn)

        if attached:
            return Outcome("held", HOLD_ATTACHED)
        if busy:
            return Outcome("held", HOLD_BUSY)
        turn, held = self._reserve(agent, batch)
        return held or self._turn(provider, session, notice, cwd, turn, agent.get("flags"))

    def _reserve(self, agent, batch):
        """(turn, None), or (None, the held outcome) once a loop limit is reached."""
        try:
            return self.receipts.reserve(agent["id"], batch), None
        except LimitExceeded as exc:
            return None, Outcome("held", HOLD_LIMIT + ": " + str(exc))

    def _book(self):
        """The thread book: the host's, or else the studio's own, found through ``hint``."""
        return self.book or getattr(getattr(self.hint, "__self__", None), "book", None)

    def _hermes(self, provider, agent, batch, cwd):
        """One turn without tools, carrying the full text of ``batch`` and counted under the seat's task."""
        if self.attach is not None and self.attach.attached(agent["provider"], agent["session"]):
            return Outcome("held", HOLD_ATTACHED)
        if agent.get("busy") or _provider_busy(provider, agent["session"]):
            return Outcome("held", HOLD_BUSY)
        book = self._book()
        if book is None:
            return Outcome("held", HOLD_LIMIT + ": TAKAMA could not read these messages for "
                           + str(agent.get("name") or "the seat") + ", so nothing was sent")
        if agent.get("role") == "main":
            from agents import hermes_main
            if len(batch) != 1 or not hermes_main.approved(book, agent, batch[0]):
                return Outcome("held", HOLD_LIMIT + ": Hermes Main requires a reviewed desk message")
            key = batch[0]["body"].removeprefix("entry ")
            notice = hermes_main.INTRO + book.store.tables["thread_entries"][key]["text"]
            bucket = hermes_main.task(agent["session"])
        else:
            notice = hermes_notice(book, agent, batch)
            bucket = costs.task(agent["id"])
        turn, held = self._reserve(agent, batch)
        return held or self._turn(provider, agent["session"], notice, cwd, turn, agent.get("flags"), task=bucket)

    def _turn(self, provider, session, notice, cwd, turn, flags=None, task=None):
        """Run a reserved turn. A refused call is released, and so is one that met its plan's limit, whose messages come again.
        One TAKAMA ended is complete, other failures are uncertain."""
        try:
            ref = provider.deliver(session, notice, cwd=cwd, flags=flags or [], **({"task": task} if task else {}))
        except CallCapped as exc:
            self.receipts.finish(turn["id"], "released", detail=str(exc))
            return Outcome("held", HOLD_LIMIT + ": " + str(exc))
        except TurnEnded as exc:
            self.receipts.finish(turn["id"], "completed", detail=str(exc))
            return Outcome("turn", str(exc), self.receipts.turn(turn["id"]))
        except ProviderError as exc:
            if self.plan_limit is not None and self.plan_limit(str(exc)):
                self.receipts.finish(turn["id"], "released", detail=str(exc))
                return Outcome("held", HOLD_PLAN, self.receipts.turn(turn["id"]))
            self.receipts.finish(turn["id"], "uncertain", detail=str(exc))
            return Outcome("held", HOLD_UNCERTAIN, self.receipts.turn(turn["id"]))
        self.receipts.submitted(turn["id"], ref)
        return Outcome("turn", None, self.receipts.turn(turn["id"]))

    def turn_ended(self, turn_id, *, ok=True, detail=None):
        """The brand reported that the turn is over: a Stop hook, a rollout or a process exit."""
        self.receipts.finish(turn_id, "completed" if ok else "uncertain", detail=detail)


# -- a seat without tools --------------------------------------------------------------------------

def hermes_notice(book, agent, batch):
    """The whole notice: the frame, then each message's sender, room and text, cut at the two limits and saying so."""
    entries = book.store.tables.get("thread_entries", {})
    parts = []
    for index, item in enumerate(batch, 1):
        entry_id = str(item.get("body") or "").replace("entry ", "", 1)
        entry = entries.get(entry_id) or {}
        thread = item.get("thread") or entry.get("thread")
        text = entry.get("text")
        if text is None and thread:
            try:
                text = book.texts(thread).get(entry_id)
            except (KeyError, TypeError, AttributeError):
                text = None
        text = str(text or "").strip() or "(this message has no text)"
        if len(text) > MAX_HERMES_MESSAGE:
            text = text[:MAX_HERMES_MESSAGE] + "\n(cut here: the message is longer)"
        record = book.thread(thread) if thread else None
        sender = book.names.get(entry.get("from"), entry.get("from") or "someone")
        where = ' in "' + str(record.get("title"))[:80] + '"' if record and record.get("title") else ""
        parts.append("--- Message " + str(index) + " of " + str(len(batch)) + ", from " + str(sender) + where
                     + " ---\n" + text)
    noun = "message" if len(batch) == 1 else "messages"
    notice = HERMES_FRAME.format(count=len(batch), noun=noun, name=agent.get("name") or "seat") + "\n\n" \
        + "\n\n".join(parts)
    if len(notice) > MAX_HERMES_NOTICE:
        notice = notice[:MAX_HERMES_NOTICE] + "\n(cut here: the messages are longer)"
    return notice


def _provider_busy(provider, session):
    """Whether a turn is running. An unknown state counts as busy: holding is safe, waking is not."""
    try:
        return provider.status(session).busy
    except ProviderError:
        return True
