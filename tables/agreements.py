"""What a project agreed: short lines its agents read before they work, and can question.

Agents suggest a line or doubt one, with a reason. Only the owner makes a line stand, changes it or lets it go. A line
never gives a permission.
"""
from __future__ import annotations

from tables.spatial_base import _require, _seat, _text, _validate, _world
from core.studio_base import ToolError, _now_iso

STANDING, WAITING, DOUBTS, VERSIONS = 40, 6, 4, 12  # per project, per project, per line, per line
LINE, WHY = 240, 400


def _words(value, limit, field, *, optional=False):
    if optional and value in (None, ""):
        return ""
    _text(value, limit, field)
    return " ".join(value.split())


def _of(t, world):
    """A project's lines, oldest first."""
    return sorted((a for a in t.get("agreements", {}).values() if a and a["world"] == world), key=lambda a: a["at"])


def _find(t, key, world=None):
    found = t.get("agreements", {}).get(key) if isinstance(key, str) else None
    _require(found and world in (None, found["world"]), "No agreement with that id")
    return found


def _open(a):
    """The doubts nobody answered yet."""
    return [d for d in a["doubts"] if not d.get("answer")]


def standing(t, world):
    """What an agent of this project sees with its canvas."""
    return [{"id": a["id"], "text": a["text"], **({"why": a["why"]} if a["why"] else {}),
             **({"questioned": True} if _open(a) else {})} for a in _of(t, world) if a["state"] == "stands"]


def _new(t, sequence, world, by, name, text, why, source, state):
    same = " ".join(text.lower().split())
    _require(not any(a["text"].lower() == same and a["state"] != "ended" for a in _of(t, world)), "That is already here")
    return {"id": "agreed_" + str(sequence + 1), "world": world, "by": by, "name": name, "text": text, "why": why,
            "at": _now_iso(), "state": state, "versions": [], "doubts": [], **({"from": source} if source else {})}


def _reworded(a, text, why, because=None):
    """The line with new words, keeping the ones before."""
    if text == a["text"]:
        return {**a, "why": why}
    was = {"text": a["text"], "until": _now_iso(), **({"why": why} if why else {}), **({"because": because} if because else {})}
    return {**a, "text": text, "why": why, "versions": (a["versions"] + [was])[-VERSIONS:]}


def tool(studio, agent_id, args):
    """An agent looks, suggests a line or doubts one."""
    _validate(args, 8 * 1024)
    action = args.get("action")
    fields = {"look": {"world"}, "suggest": {"world", "text", "why"}, "doubt": {"agreement", "why", "instead"}}
    _require(action in fields, "Choose look, suggest or doubt")
    _require(set(args) - {"action"} <= fields[action], action + " takes " + ", ".join(sorted(fields[action])))
    with studio.store.transaction():
        seat, world = _seat(studio, agent_id)
        t = studio.store.tables
        main = seat["role"] == "main"
        if args.get("world") is not None:
            _require(main or args["world"] == world, "Those belong to another project")
            world = args["world"]
            _world(t, world)
        if action == "look":
            return {"agreed": standing(t, world),
                    "suggested": [{k: a[k] for k in ("id", "text", "why", "name")} for a in _of(t, world) if a["state"] == "suggested"],
                    "notice": "About the work only. Nothing here gives a permission."}
        why = _words(args.get("why"), WHY, "why")
        if action == "suggest":
            _require(sum(a["state"] == "suggested" for a in _of(t, world)) < WAITING, "Enough suggestions wait for Robin already")
            a = _new(t, studio.store.sequence, world, agent_id, seat["name"], _words(args.get("text"), LINE, "text"), why, None, "suggested")
            said = seat["name"] + " suggests agreeing on “" + a["text"] + "”"
        else:
            a = _find(t, args.get("agreement"), None if main else world)
            _require(a["state"] == "stands", "That one doesn't stand now")
            _require(not any(d["by"] == agent_id for d in _open(a)), "You already questioned it. Robin will answer")
            _require(len(_open(a)) < DOUBTS, "Enough doubts wait for Robin on this one")
            instead = _words(args.get("instead"), LINE, "instead", optional=True)
            doubt = {"id": "doubt_" + str(studio.store.sequence + 1), "by": agent_id, "name": seat["name"], "why": why,
                     "at": _now_iso(), **({"instead": instead} if instead else {})}
            a = {**a, "doubts": ([d for d in a["doubts"] if d.get("answer")][-8:] + _open(a) + [doubt])}
            said = seat["name"] + " questions “" + a["text"] + "”"
        studio.store.commit({"agreements": {a["id"]: a}})
        studio.note(said, agent=agent_id, world=a["world"])
        return {"agreement": a["id"], "state": "Robin decides. Until then, work with what stands."}


def view(t, world):
    _world(t, world)
    return {"world": world, "items": _of(t, world)}


def owner(studio, body):
    """The owner writes a line, accepts a suggestion, answers a doubt, changes a line or lets it go."""
    _validate(body, 16 * 1024)
    act = body.get("agreed")
    _require(set(body) == {"agreed"} and isinstance(act, dict) and isinstance(act.get("world"), str) and len(act) <= 2,
             "Give a project and one action")
    with studio.store.transaction():
        t, world = studio.store.tables, act["world"]
        _world(t, world)
        verb = next((k for k in act if k != "world"), None)
        if verb is None:
            return view(t, world)
        give = act[verb]
        allowed = {"add": {"text", "why", "from"}, "change": {"id", "text", "why", "doubt"}, "accept": {"id"},
                   "keep": {"id", "doubt", "why"}, "end": {"id"}, "back": {"id"}, "remove": {"id"}}
        _require(verb in allowed and isinstance(give, dict) and set(give) <= allowed[verb], "Choose one action")
        if verb in ("add", "accept", "back"):
            _require(sum(a["state"] == "stands" for a in _of(t, world)) < STANDING, "That is a lot to remember. Let one go first")
        if verb == "add":
            source = give.get("from")
            _require(source is None or isinstance(source, dict) and set(source) <= {"title", "piece"}, "Say where it came from")
            source = source and {k: _words(v, 120, k) for k, v in source.items()}
            a = _new(t, studio.store.sequence, world, "robin", "You", _words(give.get("text"), LINE, "text"),
                     _words(give.get("why"), WHY, "why", optional=True), source, "stands")
        else:
            a = _find(t, give.get("id"), world)
        if verb in ("change", "keep") and give.get("doubt") is not None:
            doubt = next((d for d in _open(a) if d["id"] == give["doubt"]), None)
            _require(doubt, "That doubt is answered")
            answer = {"answer": "changed" if verb == "change" else "kept", **({"reply": _words(give.get("why"), WHY, "why")} if verb == "keep" and give.get("why") else {})}
            a = {**a, "doubts": [{**d, **answer} if d["id"] == doubt["id"] else d for d in a["doubts"]]}
        elif verb == "keep":
            raise ToolError("Choose a doubt")
        if verb == "change":
            text = _words(give.get("text"), LINE, "text")
            a = _reworded(a, text, _words(give.get("why"), WHY, "why", optional=True), doubt["name"] if give.get("doubt") is not None else None)
        elif verb in ("accept", "back"):
            a = {**a, "state": "stands"}
        elif verb == "end":
            a = {**a, "state": "ended", "ended": _now_iso()}
        studio.store.commit({"agreements": {a["id"]: None if verb == "remove" else a}})
        return view(studio.store.tables, world)
