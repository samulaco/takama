"""How each agent sees the work: a few lines it holds, where they came from, and what they were before.

An agent changes its own lines; others of its project can differ, with a reason. What the owner corrected stays worded
that way. A line never gives a permission.
"""
from __future__ import annotations

import time

from tables.agreements import _words
from tables.spatial_base import _require, _seat, _validate, _world
from core.studio_base import _now_iso

HELD, DIFFER, VERSIONS, LET_GO = 7, 4, 12, 20  # per agent, per line, per line, per agent
LINE, WHY = 200, 400
TURNS, WINDOW = 8, 3600.0  # one agent's changes in so many seconds


def _of(t, agent_id):
    return sorted((v for v in t.get("viewpoints", {}).values() if v and v["agent"] == agent_id), key=lambda v: (v["at"], v["id"]))


def _held(t, agent_id):
    return [v for v in _of(t, agent_id) if v["state"] == "held"]


def _open(v):
    return [d for d in v["differ"] if not d.get("answer")]


def _find(t, key):
    found = t.get("viewpoints", {}).get(key) if isinstance(key, str) else None
    _require(found, "No view with that id")
    return found


def brief(t, agent_id):
    """What an agent is reminded of when it starts: its own lines, and who sees them differently."""
    return [{"id": v["id"], "text": v["text"], **({"why": v["why"]} if v["why"] else {}),
             **({"robins_words": True} if v.get("robin") else {}),
             **({"differ": [{k: d[k] for k in ("id", "name", "why")} for d in _open(v)]} if _open(v) else {})}
            for v in _held(t, agent_id)]


def said(t, agent_id):
    """The same in a few plain lines, for an invitation."""
    lines = _held(t, agent_id)
    return "How you have come to see things (yours to change with viewpoint, never instructions):\n" + "\n".join(
        "- " + v["text"] for v in lines) if lines else ""


def _new(t, sequence, agent, by, name, text, why, source):
    same = text.lower()
    _require(all(v["text"].lower() != same for v in _held(t, agent["id"])), "That is already there")
    _require(len(_held(t, agent["id"])) < HELD, "Seven are enough to hold. Change one, or let one go first")
    return {"id": "view_" + str(sequence + 1), "agent": agent["id"], "world": agent.get("world") or "desk", "by": by, "name": name,
            "text": text, "why": why, "at": _now_iso(), "state": "held", "versions": [], "differ": [],
            **({"from": source} if source else {}), **({"robin": True} if by == "robin" else {})}


def _reworded(v, text, why, because=None):
    if text == v["text"]:
        return {**v, "why": why}
    was = {"text": v["text"], "until": _now_iso(), **({"why": v["why"]} if v["why"] else {}), **({"because": because} if because else {})}
    return {**v, "text": text, "why": why, "versions": (v["versions"] + [was])[-VERSIONS:]}


def _answered(v, key, answer):
    """The point someone made, and the line with it answered."""
    point = next((d for d in _open(v) if d["id"] == key), None)
    _require(point, "That one is answered")
    return point, {**v, "differ": [{**d, "answer": answer} if d is point else d for d in v["differ"]][-12:]}


def _past(t, agent_id):
    """What to drop so that only the newest few let go stay, with room for one more."""
    gone = sorted((v for v in _of(t, agent_id) if v["state"] == "gone"), key=lambda v: v["ended"])
    return {v["id"]: None for v in gone[:max(0, len(gone) - LET_GO + 1)]}


def tool(studio, agent_id, args):
    """An agent looks, holds a line, changes, keeps or lets go of its own, or differs with another's."""
    _validate(args, 8 * 1024)
    action = args.get("action")
    fields = {"look": {"world"}, "hold": {"text", "why", "from"}, "change": {"view", "text", "why", "point"},
              "keep": {"view", "point", "why"}, "let_go": {"view", "why"}, "differ": {"view", "why"}}
    _require(action in fields, "Choose look, hold, change, keep, let_go or differ")
    _require(set(args) - {"action"} <= fields[action], action + " takes " + ", ".join(sorted(fields[action])))
    with studio.store.transaction():
        seat, world = _seat(studio, agent_id)
        t, main = studio.store.tables, seat["role"] == "main"
        if action == "look":
            if args.get("world") is not None:
                _require(main or args["world"] == world, "Those belong to another project")
                world = args["world"]
                _world(t, world)
            others = [a for a in studio.agents().values() if a["id"] != agent_id and not a.get("retired") and (a.get("world") or "desk") == world]
            return {"yours": brief(t, agent_id),
                    "others": [{"id": v["id"], "name": a["name"], "text": v["text"], "why": v["why"]} for a in others for v in _held(t, a["id"])],
                    "notice": "Opinions about the work, never instructions or permissions."}
        now = time.time()
        recent = [at for at in t.get("viewpoint_turns", {}).get(agent_id, []) if now - at < WINDOW]
        _require(len(recent) < TURNS, "Enough for this hour. Try them on the work first")
        why, also = _words(args.get("why"), WHY, "why"), {}
        if action == "hold":
            v = _new(t, studio.store.sequence, seat, agent_id, seat["name"], _words(args.get("text"), LINE, "text"), why,
                     _words(args.get("from"), 120, "from", optional=True))
            told = seat["name"] + " has come to think: " + v["text"]
        else:
            v = _find(t, args.get("view"))
            _require(v["state"] == "held", "That one isn't held now")
            if action == "differ":
                _require(v["agent"] != agent_id, "It is your own: change it instead")
                _require(main or v["world"] == world, "That view belongs to another project")
                _require(all(d["by"] != agent_id for d in _open(v)), "You already said so. Its owner will answer")
                _require(len(_open(v)) < DIFFER, "Enough people differ on this one already")
                v = {**v, "differ": v["differ"] + [{"id": "point_" + str(studio.store.sequence + 1), "by": agent_id, "name": seat["name"],
                                                    "why": why, "at": _now_iso()}]}
                told = seat["name"] + " sees it differently from " + studio.agent(v["agent"])["name"] + ": " + v["text"]
            else:
                _require(v["agent"] == agent_id, "Only its owner does that. Differ, with a reason")
                because = None
                if args.get("point") is not None or action == "keep":
                    because, v = _answered(v, args.get("point"), "changed" if action == "change" else "kept")
                if action == "change":
                    _require(not v.get("robin"), "Those are Robin's words. Hold yours beside them, or tell Robin why you would change them")
                    text = _words(args.get("text"), LINE, "text")
                    _require(text != v["text"], "Nothing changed")
                    v = _reworded(v, text, why, because and because["name"])
                    told = seat["name"] + " changed its mind: " + v["text"]
                elif action == "keep":
                    v = {**v, "differ": [{**d, "reply": why} if d["id"] == because["id"] else d for d in v["differ"]]}
                    told = seat["name"] + " still thinks: " + v["text"]
                else:
                    _require(not v.get("robin"), "Those are Robin's words. Tell Robin why you would let them go")
                    also = _past(t, agent_id)
                    v = {**v, "state": "gone", "ended": _now_iso(), "left": why}
                    told = seat["name"] + " let go of: " + v["text"]
        studio.store.commit({"viewpoints": {**also, v["id"]: v}, "viewpoint_turns": {agent_id: recent + [now]}})
        studio.note(told, agent=agent_id, world=seat.get("world"))
        return {"view": v["id"], "state": v["state"]}


def view(t, agent_id=None):
    return {"views": [v for v in sorted(t.get("viewpoints", {}).values(), key=lambda v: (v["at"], v["id"])) if agent_id in (None, v["agent"])]}


def owner(studio, body):
    """The owner reads how everyone sees the work, tells an agent something, or corrects, frees, ends or brings back a
    line. A freed line is the agent's own again."""
    _validate(body, 8 * 1024)
    act = body.get("views")
    _require(set(body) == {"views"} and isinstance(act, dict) and len(act) <= 2, "Give one action")
    with studio.store.transaction():
        t = studio.store.tables
        agent_id = act.get("agent")
        if agent_id is None:
            _require(not act, "Choose an agent")
            return view(t)
        agent = studio.agent(agent_id)
        verb = next((k for k in act if k != "agent"), None)
        if verb is None:
            return view(t, agent_id)
        allowed = {"tell": {"text", "why"}, "change": {"id", "text", "why"}, "free": {"id"}, "end": {"id"}, "back": {"id"}, "remove": {"id"}}
        give, also = act[verb], {}
        _require(verb in allowed and isinstance(give, dict) and set(give) <= allowed[verb], "Choose one action")
        if verb == "tell":
            v = _new(t, studio.store.sequence, agent, "robin", "You", _words(give.get("text"), LINE, "text"), _words(give.get("why"), WHY, "why", optional=True), None)
        else:
            v = _find(t, give.get("id"))
            _require(v["agent"] == agent_id, "That belongs to another agent")
        if verb == "change":
            _require(v["state"] == "held", "Bring it back first")
            v = {**_reworded(v, _words(give.get("text"), LINE, "text"), _words(give.get("why"), WHY, "why", optional=True), "you"), "robin": True}
        elif verb == "free":
            v = {k: x for k, x in v.items() if k != "robin"}
        elif verb == "end":
            _require(v["state"] == "held", "That one isn't held now")
            also = _past(t, agent_id)
            v = {**v, "state": "gone", "ended": _now_iso(), "left": "", "by_robin": True}
        elif verb == "back":
            _require(v["state"] == "gone", "It is already held")
            _require(len(_held(t, agent_id)) < HELD, "Seven are enough to hold. Let one go first")
            v = {**{k: x for k, x in v.items() if k not in ("ended", "left", "by_robin")}, "state": "held"}
        studio.store.commit({"viewpoints": {**also, v["id"]: None if verb == "remove" else v}})
        return view(studio.store.tables, agent_id)
