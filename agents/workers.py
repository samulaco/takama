"""Worker supervision: status lines, time limits, and what a PM can do with its own workers.

A worker past a limit is marked stuck and its PM is told. The owner gets one card when the PM did not follow up in
time, when that did not help, or when there is no PM. None of this calls a model.
A PM reaches the workers of its own project, Main may list and peek in any, and the owner may do everything.
"""
from __future__ import annotations

import re
import threading
import time
from datetime import datetime, timezone

from core import costs
from core import studio_base

LIMITS = {"start": 3 * 60, "first_output": 10 * 60, "report": 20 * 60}  # seconds
FOLLOW_UP_WAIT = 3 * 60  # seconds after the PM's follow-up
PM_WAIT = 5 * 60  # seconds for the PM to follow up
KINDS = ("working", "blocked", "done", "failed")
STATUS_MAX = 200  # characters
DONE_MAX = 600  # characters
PEEK_MAX = 2000  # characters in all
NUDGE_MAX = 500
STOP_IT, RESTART_IT, LEAVE_IT = "Stop it", "Restart it", "Leave it for now"
CARD_OPTIONS = [STOP_IT, RESTART_IT, LEAVE_IT]
OWNER_ACTIONS = ("worker_peek", "worker_pause", "worker_resume", "worker_stop", "worker_restart")


# -- one status line -------------------------------------------------------------------------------

def _iso():
    return datetime.now(timezone.utc).isoformat()


def _minutes(seconds):
    return str(max(1, round(seconds / 60))) + " minute" + ("" if round(seconds / 60) == 1 else "s")


def clean_status(kind, text):
    """(kind, text) checked and cut to one line; ``done`` keeps up to four."""
    if kind not in KINDS:
        raise studio_base.ToolError("status kind is one of " + ", ".join(KINDS))
    if not isinstance(text, str) or not text.strip():
        raise studio_base.ToolError("write one short line after the kind")
    if kind == "done":
        lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()][:4]
        return kind, "\n".join(lines)[:DONE_MAX]
    return kind, " ".join(text.split())[:STATUS_MAX]


def line(status):
    """``kind: text`` as a PM reads it."""
    return (status["kind"] + ": " + status["text"].split("\n")[0]) if status else None


def summary_of(text, limit=3):
    """The first ``limit`` plain lines of a report, for an automatic ``done``."""
    lines = []
    for raw in str(text or "").splitlines():
        stripped = re.sub(r"^[\s>#*\-+•\d.)]+", "", raw).replace("**", "").replace("`", "").strip()
        if stripped and not stripped.startswith("<"):
            lines.append(stripped[:160])
        if len(lines) == limit:
            break
    return "\n".join(lines)


class Supervisor:
    def __init__(self, host, *, clock=time.time):
        self.host = host
        self.studio = host.studio
        self.clock = clock
        self.limits = dict(LIMITS)
        self.lock = threading.RLock()
        # worker id -> {"cond", "t0", "last", "doing"}, kept in the store over a restart
        self.track = {k: dict(v) for k, v in self._tables("worker_clocks").items()}

    def _keep_clock(self, agent_id, before):
        """Store a worker's clock when it changed; None drops it."""
        after = self.track.get(agent_id)
        if after != before:
            self.studio.store.commit({"worker_clocks": {agent_id: dict(after) if after else None}})

    def _drop_clock(self, agent_id):
        before = self.track.pop(agent_id, None)
        if before is not None:
            self._keep_clock(agent_id, before)

    # -- status lines ------------------------------------------------------------------------------

    def _tables(self, name):
        return self.studio.store.tables.get(name, {})

    def status_of(self, agent_id):
        return self._tables("worker_status").get(agent_id)

    def stuck_of(self, agent_id):
        return self._tables("worker_stuck").get(agent_id)

    def record_status(self, agent_id, kind, text):
        """Keep a worker's latest line. One after a stuck mark ends it at the next ``tick``."""
        kind, text = clean_status(kind, text)
        record = {"kind": kind, "text": text, "at": _iso(), "ts": self.clock()}
        self.studio.store.commit({"worker_status": {agent_id: record}})
        return record

    def status(self, caller, kind, text):
        """The ``status`` tool: a worker's own line."""
        me = self.studio.agent(caller)
        if me["role"] != "worker":
            raise studio_base.ToolError("status is a worker's tool: a PM or Main reports with report")
        record = self.record_status(caller, kind, text)
        if record["kind"] in ("blocked", "failed") and me.get("parent"):
            self._tell_parent(me, "TAKAMA: " + me["name"] + " says " + line(record) + ".")
        return {"recorded": line(record)}

    def on_report(self, agent, text, files):
        """A worker's report counts as its ``done``."""
        if agent.get("role") != "worker":
            return
        body = summary_of(text)
        names = [f for f in (files or []) if isinstance(f, str)][:4]
        if names:
            body = ", ".join("`" + n + "`" for n in names) + "\n" + body
        try:
            self.record_status(agent["id"], "done", body or "reported")
        except studio_base.ToolError:
            pass

    # -- who is reachable --------------------------------------------------------------------------

    def workers_of(self, world):
        return [a for a in self.studio.agents().values() if a.get("role") == "worker" and a.get("world") == world
                and not a.get("retired")]

    def scoped(self, caller, target, *, may_be_main=False):
        """The worker (id or name) that ``caller`` may reach: a PM its own project's, Main any with ``may_be_main``."""
        me = self.studio.agent(caller)
        if me["role"] == "main" and may_be_main:
            pool = [a for a in self.studio.agents().values() if a.get("role") == "worker" and not a.get("retired")]
        elif me["role"] == "pm":
            pool = self.workers_of(me.get("world"))
        else:
            raise studio_base.ToolError("that is a PM's tool")
        key = str(target or "").strip().casefold()
        found = [a for a in pool if a["id"] == target or a["name"].casefold() == key]
        if len(found) != 1:
            raise studio_base.ToolError("no worker called " + str(target)[:60] + (" in your project" if me["role"] == "pm"
                                                                                  else "") + "; list them with workers")
        return found[0]

    # -- state and views ---------------------------------------------------------------------------

    def state_of(self, agent):
        if agent.get("failed"):
            return "failed"
        if agent.get("stopped") or agent.get("retired"):
            return "resting"
        if self.stuck_of(agent["id"]):
            return "stuck"
        if agent.get("paused"):
            return "paused"
        if agent.get("held_uncertain"):
            return "held"
        if agent.get("session") is None:
            return "starting"
        return "working" if agent.get("busy") else "idle"

    def cost_of(self, agent):
        """{tokens, cached, note} of the worker's current session; tokens None when its brand reports none."""
        if agent.get("provider") == "hermes":
            return {"tokens": None, "cached": None, "note": "pay-per-use; TAKAMA counts its calls"}
        roots = self.studio.cost_roots or {}
        total = costs.session_total(agent, claude_root=roots.get("claude"), codex_root=roots.get("codex"))
        if total is None:
            return {"tokens": None, "cached": None, "note": "not reported"}
        return {"tokens": total["tokens"], "cached": total["cached"], "note": None}

    def row(self, agent, now=None):
        """One worker as the project view and the PM's ``workers`` show it."""
        now = self.clock() if now is None else now
        status = self.status_of(agent["id"])
        stuck = self.stuck_of(agent["id"])
        shown = None
        if status:
            shown = {"kind": status["kind"], "text": status["text"], "at": status["at"],
                     "age_s": max(0, int(now - status["ts"]))}
        return {"id": agent["id"], "name": agent["name"], "role": agent.get("preset") or "worker",
                "provider": agent.get("provider"), "model": agent.get("model"), "state": self.state_of(agent),
                "status": shown, "stuck": stuck["reason"] if stuck else None, "cost": self.cost_of(agent)}

    def view(self, world):
        """Every worker of a project, one ``row`` each."""
        return [self.row(a) for a in self.workers_of(world)]

    def peek(self, agent):
        """A worker's last status, last report and latest activity, at most ``PEEK_MAX`` characters in all."""
        now = self.clock()
        row = self.row(agent, now)
        report = None
        reports = [e for e in self.studio.book.of_kind("report") if e.get("from") == agent["id"]]
        if reports:
            newest = max(reports, key=lambda e: e["at"])
            texts = self.studio.book.texts(newest["thread"])
            report = " ".join(str(texts.get(newest["id"]) or newest.get("text") or "").split())
        doing = self.studio.doing.get(agent["id"])
        activity = [r["text"][:120] for r in self._tables("activity").values() if r.get("agent") == agent["id"]][-6:]
        out = {"worker": agent["name"], "state": row["state"], "status": row["status"], "stuck": row["stuck"],
               "now": doing["text"] if doing else None, "report": report, "activity": activity}
        room = PEEK_MAX - len(repr({**out, "report": None}))
        if report and len(report) > max(200, room):
            out["report"] = report[:max(200, room) - 1] + "…"
        while len(repr(out)) > PEEK_MAX and out["activity"]:
            out["activity"].pop(0)
        if len(repr(out)) > PEEK_MAX and out["report"]:
            out["report"] = out["report"][:max(0, len(out["report"]) - (len(repr(out)) - PEEK_MAX) - 1)] + "…"
        return out

    # -- tools agents call -------------------------------------------------------------------------

    def tool(self, caller, name, args):
        me = self.studio.agent(caller)
        if name == "status":
            return self.status(caller, args.get("kind"), args.get("text"))
        if name in ("workers", "peek"):
            if me["role"] not in ("pm", "main"):
                raise studio_base.ToolError(name + " is for a PM or Main")
            if name == "workers":
                if me["role"] == "pm":
                    return {"workers": self.view(me.get("world"))}
                world = args.get("project") or args.get("world")
                if world:
                    return {"workers": self.view(self._world_id(world))}
                return {"projects": [{"project": w, "workers": self.view(w)} for w in self._tables("worlds")
                                     if w != "desk" and self.workers_of(w)]}
            return self.peek(self.scoped(caller, args.get("worker"), may_be_main=True))
        if me["role"] != "pm":
            raise studio_base.ToolError(name + " is the PM's or Robin's call: ask the project's PM")
        worker = self.scoped(caller, args.get("worker"))
        by = me["name"]
        if name == "nudge":
            return self.nudge(me, worker, args.get("text"))
        if name == "pause":
            return self.pause(worker, by="pm", who=by)
        if name == "resume":
            return self.resume(worker, by="pm", who=by)
        if name == "stop":
            return self.stop(worker, by="pm", who=by, reason=args.get("reason"))
        if name == "restart":
            return self.restart(worker, by="pm", who=by)
        raise studio_base.ToolError("unknown tool")

    def _world_id(self, value):
        worlds = self._tables("worlds")
        if value in worlds:
            return value
        key = str(value).casefold()
        for world_id, record in worlds.items():
            if str(record.get("name") or "").casefold() == key:
                return world_id
        raise studio_base.ToolError("no project called " + str(value)[:60])

    # -- actions -----------------------------------------------------------------------------------

    def nudge(self, pm, worker, text):
        if not isinstance(text, str) or not text.strip():
            raise studio_base.ToolError("write a short message")
        text = " ".join(text.split())[:NUDGE_MAX]
        if worker.get("stopped") or worker.get("failed"):
            raise studio_base.ToolError(worker["name"] + " is not running: restart it, or leave it")
        entry = self.studio.post(pm["id"], self.studio._pair_thread(pm, worker), text, to=[worker["id"]],
                                 kind="message")
        self.followed_up(worker["id"])
        return {"sent": entry["id"], "to": worker["name"]}

    def pause(self, worker, *, by, who):
        if worker.get("stopped") or worker.get("failed"):
            raise studio_base.Conflict(worker["name"] + " is not running")
        if worker.get("paused") == studio_base.HELD_BY_ROBIN and by != "robin":
            raise studio_base.Conflict("Robin holds " + worker["name"] + "; only Robin can release it")
        self.studio.hold(worker["id"], by=by)
        self.studio.note(who + " paused " + worker["name"], agent=worker["id"], world=worker.get("world"))
        return {"paused": worker["id"]}

    def resume(self, worker, *, by, who):
        """Let a paused worker go on. The owner's release also clears an uncertain last turn; a PM frees only its own
        hold."""
        paused = worker.get("paused")
        if by == "robin":
            if not paused and not worker.get("held_uncertain"):
                raise studio_base.Conflict(worker["name"] + " is not paused")
            self.studio.release(worker["id"])
        else:
            if paused != studio_base.HELD_BY_PM:
                raise studio_base.Conflict(worker["name"] + (" is not paused by you" if not paused else
                                                            " is held by Robin or by its turn budget; only Robin can release it"))
            self.studio.update(worker["id"], paused=None, paused_chains=None)
        self.studio.note(who + " resumed " + worker["name"], agent=worker["id"], world=worker.get("world"))
        self.clear(worker["id"])
        return {"resumed": worker["id"]}

    def stop(self, worker, *, by, who, reason=None):
        reason = " ".join(str(reason or "").split())[:160]
        result = self.host.stop_worker(worker, by=by, who=who, reason=reason)
        self.clear(worker["id"])
        return result

    def restart(self, worker, *, by, who):
        result = self.host.restart_agent(worker, by_robin=by == "robin", who=who)
        self.clear(worker["id"])
        self._drop_clock(worker["id"])
        return result

    def robin_action(self, name, body):
        """The owner's ``worker_*`` actions: any worker, and only workers."""
        worker = self.studio.agent(body.get("agent"))
        if worker.get("role") != "worker":
            raise studio_base.ToolError(worker["name"] + " is not a worker; use stop for a PM")
        if name == "worker_peek":
            return self.peek(worker)
        if name == "worker_pause":
            return self.pause(worker, by="robin", who="Robin")
        if name == "worker_resume":
            return self.resume(worker, by="robin", who="Robin")
        if name == "worker_stop":
            return self.stop(worker, by="robin", who="Robin", reason=body.get("reason"))
        if name == "worker_restart":
            return self.restart(worker, by="robin", who="Robin")
        raise studio_base.ToolError("unknown action")

    # -- stuck workers -----------------------------------------------------------------------------

    def followed_up(self, agent_id):
        record = self.stuck_of(agent_id)
        if record and not record.get("followed_up"):
            self.studio.store.commit({"worker_stuck": {agent_id: {**record, "followed_up": self.clock()}}})

    def clear(self, agent_id):
        if self.stuck_of(agent_id):
            self.studio.store.commit({"worker_stuck": {agent_id: None}})

    def _tell_parent(self, agent, text):
        parent = self.studio.agents().get(agent.get("parent") or "")
        if not parent or parent.get("stopped") or parent.get("failed"):
            return False
        try:
            self.studio.host_note(agent, text)
            return True
        except (studio_base.ToolError, KeyError, PermissionError, ValueError):
            return False

    def _condition(self, agent):
        """What the worker waits on: ``start``, ``held``, ``busy``, or None when nothing is expected of it.
        A first turn is ``busy``: Codex gives a session only when that turn is done."""
        if agent.get("failed") or agent.get("stopped") or agent.get("retired") or agent.get("paused"):
            return None
        if agent.get("session") is None:
            return "busy" if agent.get("first_turn") else "start"
        if agent.get("held_uncertain"):
            return "held"
        return "busy" if agent.get("busy") else None

    def tick(self, now=None):
        """Move every worker's clock on, mark those past a limit, ask the owner about those no PM moved. Never raises."""
        now = self.clock() if now is None else now
        with self.lock:
            live = set()
            for agent in list(self.studio.agents().values()):
                if agent.get("role") != "worker":
                    continue
                live.add(agent["id"])
                try:
                    self._tick_one(agent, now)
                except Exception as exc:
                    self.studio.note("Checking " + agent["name"] + " failed: " + type(exc).__name__, agent=agent["id"])
            for gone in set(self.track) - live:
                self._drop_clock(gone)

    def _tick_one(self, agent, now):
        agent_id = agent["id"]
        before = dict(self.track[agent_id]) if agent_id in self.track else None
        try:
            self._tick_clock(agent, now)
        finally:
            self._keep_clock(agent_id, before)

    def _tick_clock(self, agent, now):
        """Update when the worker last showed life, then clear, set or escalate its stuck mark."""
        agent_id = agent["id"]
        cond = self._condition(agent)
        track = self.track.get(agent_id)
        if track is None or track["cond"] != cond:
            track = self.track[agent_id] = {"cond": cond, "t0": now, "last": now, "doing": None}
        doing = self.studio.doing.get(agent_id)
        if doing and doing["at"] != track["doing"]:
            track["doing"] = doing["at"]
            track["last"] = now
        status = self.status_of(agent_id)
        if status and status["ts"] > track["last"] and cond == "busy":
            track["last"] = status["ts"]
        stuck = self.stuck_of(agent_id)
        if stuck:
            if cond != stuck["cond"] or (cond == "busy" and track["last"] >= stuck["ts"]):
                self.clear(agent_id)
                if cond is not None:
                    self.studio.note(agent["name"] + " is moving again", agent=agent_id, world=agent.get("world"))
                stuck = None
        if cond is None:
            return
        if not stuck:
            why = self._past_limit(cond, track, now)
            if why:
                self._mark(agent, cond, why, now)
            return
        self._escalate(agent, stuck, now)

    def _past_limit(self, cond, track, now):
        if cond == "start":
            if now - track["t0"] > self.limits["start"]:
                return "its session did not start within " + _minutes(self.limits["start"])
        elif cond == "held":
            if now - track["t0"] > self.limits["start"]:
                return ("its last turn is uncertain, so TAKAMA sends it nothing more until Robin releases it "
                        "(for " + _minutes(now - track["t0"]) + ")")
        elif cond == "busy":
            shown = track["last"] > track["t0"]
            limit = self.limits["report"] if shown else self.limits["first_output"]
            if now - track["last"] > limit:
                return (("no status or report for " + _minutes(limit)) if shown
                        else "no first sign of life within " + _minutes(limit))
        return None

    def _mark(self, agent, cond, why, now):
        agent_id = agent["id"]
        record = {"reason": why, "cond": cond, "ts": now, "at": _iso(), "followed_up": None, "card": None,
                  "told": False}
        self.studio.store.commit({"worker_stuck": {agent_id: record}})
        self.studio.note(agent["name"] + " is stuck: " + why, agent=agent_id, world=agent.get("world"))
        told = self._tell_parent(
            agent, "TAKAMA: " + agent["name"] + " looks stuck: " + why + ". Follow up with it once yourself before "
            "anything goes to Robin: peek to see what it is doing, nudge it to send a status, restart or stop it if "
            "it cannot go on. If it is still stuck " + _minutes(FOLLOW_UP_WAIT) + " after your follow-up, TAKAMA "
            "asks Robin.")
        if told:
            self.studio.store.commit({"worker_stuck": {agent_id: {**record, "told": True}}})
        else:
            self._escalate(agent, self.stuck_of(agent_id), now)

    def _escalate(self, agent, stuck, now):
        """One card to the owner about a stuck worker whose PM could not move it, or that has none."""
        if stuck.get("card"):
            return
        parent = self.studio.agents().get(agent.get("parent") or "") or {}
        pm_able = stuck.get("told") and not (parent.get("stopped") or parent.get("failed"))
        if pm_able:
            followed = stuck.get("followed_up")
            if followed and now - followed < FOLLOW_UP_WAIT:
                return
            if not followed and now - stuck["ts"] < PM_WAIT:
                return
        studio, world = self.studio, agent.get("world")
        room = studio.ensure_project_room(world)
        who = ("its PM followed up once" if stuck.get("followed_up") else
               "its PM did not follow up in time" if pm_able else "it has no PM to follow up")
        studio.host_joins(room)
        entry, _ = studio.book.post(room, studio_base.HOST_SENDER,
                                    agent["name"] + " is still stuck: " + stuck["reason"] + " (" + who + "). What now?",
                                    to=[studio_base.ROBIN], kind="decision",
                                    extra={"options": CARD_OPTIONS, "worker_card": agent["id"]})
        studio.store.commit({"worker_stuck": {agent["id"]: {**stuck, "card": entry["id"]}}})
        studio.note("TAKAMA asked Robin about " + agent["name"] + ", which is stuck", agent=agent["id"], world=world)

    def decided(self, card, text):
        """The owner answered a stuck worker's card. Only the card now open for that worker counts."""
        agent_id = card.get("worker_card")
        stuck = self.stuck_of(agent_id) if agent_id else None
        if card.get("from") != studio_base.HOST_SENDER or not stuck or stuck.get("card") != card.get("id"):
            return
        agent = self.studio.agents().get(agent_id)
        if agent is None or text == LEAVE_IT:
            return
        if text == STOP_IT:
            self.stop(agent, by="robin", who="Robin", reason="stuck")
        elif text == RESTART_IT:
            self.restart(agent, by="robin", who="Robin")
