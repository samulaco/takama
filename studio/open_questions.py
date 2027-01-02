"""Questions between agents that nobody answered: TAKAMA reminds once after WAIT, then shows them to the owner.

A question: the ``ask`` tool, a post with ``needs_answer``, or a message to one agent that ends by asking.
An answer is read from the conversations, not from ``reply_to``: whatever the asked agent writes to the asker afterwards.
Time counts only while Aki is open and the Mac is awake. No model is called. Hotaru answers when he wants to.
Table ``open_questions``: entry id -> the question and its clock; a settled one is removed.
"""
from __future__ import annotations

import re
import threading
import time

from agents import resident_home
from core import studio_base

TABLE = "open_questions"
WAIT = 10 * 60        # seconds, before the reminder and again after it
EVERY = 5             # seconds between looks
GAP = 120             # seconds; a longer pause restarts the clocks
TEXT = 1200
ASKS = re.compile(r"\?[\"'”’)*_`]*(\s|$)")


def asks(text):
    """Whether the last paragraph asks something. A ? inside a link does not count."""
    parts = [p for p in re.split(r"\n\s*\n", str(text or "").strip()) if p.strip()]
    return bool(parts) and bool(ASKS.search(parts[-1]))


def minutes(seconds):
    n = max(1, int(seconds // 60))
    if n >= 120:
        return str(n // 60) + " hours"
    return str(n) + (" minute" if n == 1 else " minutes")


class Questions:
    def __init__(self, host, *, clock=time.time):
        self.host, self.studio, self.clock = host, host.studio, clock
        self.lock = threading.RLock()
        self.started = self.looked = clock()

    # -- what is open ------------------------------------------------------------------------------

    def _table(self):
        return {k: q for k, q in dict(self.studio.store.tables.get(TABLE, {})).items() if q}

    def _keep(self, entry_id, record):
        self.studio.store.commit({TABLE: {entry_id: record}})

    def heard(self, entry, text, needs_answer=None):
        """Called after every agent's post. Never raises, so the message always goes out."""
        try:
            with self.lock:
                self._heard(entry, text, needs_answer)
        except Exception as exc:
            self.studio.note("Keeping a question failed: " + type(exc).__name__, agent=entry.get("from"))

    def _heard(self, entry, text, needs_answer):
        """Keep a question, or drop the ones ``needs_answer`` False takes back. Asking the same agent again replaces the earlier
        question and keeps its clock."""
        agents = self.studio.agents()
        me = agents.get(entry["from"])
        if me is None or resident_home.is_resident(me) or entry["kind"] != "message":
            return
        to = [a for a in entry.get("to") or [] if a in agents and a != me["id"] and not resident_home.is_resident(agents[a])]
        if not to:
            return
        before = [q for q in self._table().values() if q["from"] == me["id"] and q["thread"] == entry["thread"] and set(q["to"]) & set(to)]
        wants = needs_answer if isinstance(needs_answer, bool) else len(to) == 1 and asks(text)
        if not wants:
            if needs_answer is False:
                for q in before:
                    self._keep(q["id"], None)
            return
        kept = self._open(before)
        old = min(kept, key=lambda q: q["ts"]) if kept else {}
        for q in before:
            self._keep(q["id"], None)
        world = me.get("world") if me.get("world") != "desk" else agents[to[0]].get("world")
        self._keep(entry["id"], {"id": entry["id"], "thread": entry["thread"], "seq": entry["seq"], "at": entry["at"], "from": me["id"],
                                 "to": to, "world": world, "text": str(text).strip()[:TEXT], "ts": old.get("ts", self.clock()),
                                 "reminded": old.get("reminded"), "robin": old.get("robin"), "why": old.get("why")})

    def _open(self, questions):
        """Those of ``questions`` still without an answer. A worker's status line to its PM is one."""
        questions = list(questions)
        if not questions:
            return []
        said = list(self.studio.store.tables.get("thread_entries", {}).values())
        agents, worlds, out = self.studio.agents(), self.studio.store.tables.get("worlds", {}), []
        for q in questions:
            asker = agents.get(q["from"])
            asked = [agents[a] for a in q["to"] if a in agents and not agents[a].get("retired")]
            if asker is None or asker.get("retired") or not asked or (worlds.get(q["world"]) or {}).get("closed"):
                continue
            if any(self._answers(e, q) for e in said):
                continue
            if any(a.get("parent") == q["from"] and (self.host.workers.status_of(a["id"]) or {}).get("ts", 0) > q["ts"] for a in asked):
                continue
            out.append(q)
        return out

    @staticmethod
    def _answers(entry, q):
        """Whether this entry answers the question: later, and from the asked agent to the asker, or the owner's own words there."""
        here = entry["thread"] == q["thread"]
        if (entry["seq"] <= q["seq"]) if here else (entry["at"] <= q["at"]):
            return False
        if entry.get("reply_to") == q["id"] and entry["from"] in (*q["to"], studio_base.ROBIN):
            return True
        if q["from"] not in (entry.get("to") or []):
            return False
        return entry["from"] in q["to"] or (here and entry["from"] == studio_base.ROBIN)

    def open(self):
        return sorted(self._open(self._table().values()), key=lambda q: q["ts"])

    # -- the clock ---------------------------------------------------------------------------------

    def _cannot(self, agent):
        """Why this agent can't answer right now, or None."""
        if agent.get("failed"):
            return "has failed"
        if agent.get("stopped"):
            return "is resting"
        if agent.get("paused") or agent.get("held_uncertain"):
            return "is on hold"
        return None

    def tick(self, now=None, *, force=False):
        now = self.clock() if now is None else now
        with self.lock:
            if not force and 0 <= now - self.looked < EVERY:
                return
            if now - self.looked > GAP:
                self.started = now
            self.looked = now
            table = self._table()
            if not table:
                return
            still = {q["id"]: q for q in self._open(table.values())}
            for entry_id in set(table) - set(still):
                self._keep(entry_id, None)
            for q in still.values():
                if not q["robin"]:
                    try:
                        self._move(q, now)
                    except Exception as exc:
                        self.studio.note("Following a question failed: " + type(exc).__name__, agent=q["from"])

    def _move(self, q, now):
        """Remind the agents that can answer, or show the question to the owner. workers.py raises a stuck worker."""
        if (self.studio.room(q["thread"]) or {}).get("paused"):
            return
        agents = self.studio.agents()
        asked = [agents[a] for a in q["to"] if a in agents and not agents[a].get("retired")]
        if any(self.host.workers.stuck_of(a["id"]) for a in asked):
            return
        if now - max(q["reminded"] or q["ts"], self.started) < WAIT:
            return
        able = [a for a in asked if not self._cannot(a)]
        if able and not q["reminded"]:
            self._remind(q, able, now)
            self._keep(q["id"], {**q, "reminded": now})
            return
        why = None if able else asked[0]["name"] + " " + self._cannot(asked[0])
        self._keep(q["id"], {**q, "robin": now, "why": why})
        self.studio.note(self._name(q["from"]) + " still has no answer from " + self._names(q) + ": it is under Waiting for you",
                         agent=q["from"], world=q["world"])

    def _remind(self, q, asked, now):
        text = " ".join(q["text"].split())
        self.studio.host_line(q["thread"], self._name(q["from"]) + " asked you this " + minutes(now - q["ts"]) + " ago and has no answer yet: \""
                              + (text if len(text) <= 300 else text[:299].rstrip() + "…") + "\" Answer in this thread (reply_to " + q["id"]
                              + "), or say when you can. Without an answer it goes to Robin.", [a["id"] for a in asked])

    # -- what waits --------------------------------------------------------------------------------

    def _name(self, agent_id):
        return (self.studio.agents().get(agent_id) or {}).get("name") or "An agent"

    def _names(self, q):
        return " and ".join(self._name(a) for a in q["to"])

    def needs(self):
        """What waits for the owner, one item per question."""
        return [{"kind": "unanswered", "entry": q["id"], "thread": q["thread"], "agent": q["from"], "world": q["world"],
                 "title": " ".join(q["text"].split())[:140], "text": q["text"], "at": q["at"], "asked": q["to"], "asked_names": self._names(q),
                 "reminded": bool(q["reminded"]), "why": q["why"]} for q in self.open() if q["robin"]]

    def between(self):
        """The questions agents may still settle between themselves."""
        return [{"id": q["id"], "thread": q["thread"], "world": q["world"], "agent": q["from"], "name": self._name(q["from"]),
                 "asked": self._names(q), "text": q["text"], "at": q["at"], "reminded": bool(q["reminded"])} for q in self.open() if not q["robin"]]

    # -- what the owner does -----------------------------------------------------------------------

    def robin_action(self, body):
        """``question`` {entry, do: answer | again | drop, text?}."""
        entry_id, do = body.get("entry"), body.get("do")
        with self.lock:
            q = next((q for q in self.open() if q["id"] == entry_id), None)
            if q is None:
                raise studio_base.Conflict("This was answered in the meantime.")
            if do == "again":
                asked = [a for a in self.studio.agents().values() if a["id"] in q["to"] and not a.get("retired")]
                now = self.clock()
                self._remind(q, asked, now)
                self._keep(q["id"], {**q, "reminded": now, "robin": None, "why": None})
                for a in asked:
                    self.studio._reach_seat(a, by_robin=True)
                return {"entry": entry_id, "open": True}
            if do == "answer":
                text = body.get("text")
                if not isinstance(text, str) or not text.strip():
                    raise studio_base.ToolError("write an answer")
            elif do == "drop":
                text = "Go on without an answer to this."
            else:
                raise studio_base.ToolError("answer it, ask again, or drop it")
            self.studio.robin_post(q["thread"], text.strip(), reply_to=entry_id, kind="answer", to=[q["from"]])
            self._keep(entry_id, None)
            return {"entry": entry_id, "open": False}
