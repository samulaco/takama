"""What Main knows about a project without asking its PM: the PM's handoff, the ledger, the run and the cards."""

from datetime import datetime, timezone
from pathlib import Path

from core import studio_base

HANDOFF_CAP = 6000        # characters of the handoff Main gets
OPEN_SHOWN = 5
DONE_SHOWN = 5


def _iso(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat(timespec="minutes")


# -- the PM's handoff ------------------------------------------------------------------------------

def handoff_path(studio, world):
    """The PM's handoff, vault-relative, as in ``launch.seat_handoff``."""
    record = studio.store.tables.get("worlds", {}).get(world) or {}
    folder = record.get("folder")
    vault = studio.vault
    if not folder or vault is None:
        return None
    try:
        rel = Path(folder).resolve().relative_to(Path(vault).resolve()).as_posix()
    except (ValueError, OSError):
        return None
    return rel + "/TAKAMA/handoff.md"


def read_handoff(studio, world, cap=HANDOFF_CAP):
    """(text, modified iso) of the PM's handoff, or (None, None). Never follows a link."""
    rel = handoff_path(studio, world)
    if rel is None:
        return None, None
    full = Path(studio.vault) / rel
    try:
        if full.is_symlink() or not full.is_file():
            return None, None
        text = full.read_text(encoding="utf-8", errors="replace")
        modified = _iso(full.stat().st_mtime)
    except OSError:
        return None, None
    if len(text) > cap:
        text = text[:cap] + "\n… (cut at " + str(cap) + " characters; the full file is " + rel + ")"
    return text, modified


# -- one project -----------------------------------------------------------------------------------

def seat_state(agent):
    """An agent's state in words Main can use."""
    if agent is None:
        return None
    if agent.get("failed"):
        return "failed"
    if agent.get("cooldown"):
        return "waiting for a usage limit"
    if agent.get("paused") or agent.get("held_uncertain"):
        return "held for Robin"
    if agent.get("stopped"):
        return "stopped by Robin" if agent.get("rest") in ("robin", "pm") else "resting"
    return "working" if agent.get("busy") else "idle"


def open_cards(studio, world):
    """Decisions waiting for the owner about this project: from its seats, or a host card that names it."""
    seats = {a["id"] for a in studio.agents().values() if a.get("world") == world}
    out = []
    for entry in studio.book.of_kind("decision"):
        if studio_base.ROBIN not in (entry.get("to") or []):
            continue
        about = (entry.get("signal") or {}).get("world") or (entry.get("run_request") or {}).get("world")
        if entry.get("from") not in seats and about != world:
            continue
        if studio.book.replies_to(entry["id"]):
            continue
        text = studio.book.texts(entry["thread"]).get(entry["id"], "")
        out.append({"entry": entry["id"], "from": studio.book.names.get(entry.get("from"), entry.get("from")),
                    "title": (text.strip().splitlines() or [""])[0][:160]})
    return out


def project_facts(host, world):
    """Everything Main may say about a project."""
    studio = host.studio
    record = studio.store.tables.get("worlds", {}).get(world) or {}
    pm = studio.project_pm(world)
    keeper = host.keeper
    items = list((keeper._book(world).get("items") or {}).values())
    counts = {}
    for item in items:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    active = sorted((i for i in items if i["status"] in ("open", "doing", "ready")), key=lambda i: i["n"])
    finished = sorted((i for i in items if i["status"] == "done"), key=lambda i: i.get("updated") or 0)
    facts = {"world": world, "name": record.get("name") or world,
             "pm": {"name": pm["name"], "state": seat_state(pm), "provider": pm.get("provider")} if pm else None,
             "ledger": {"counts": counts,
                        "open": [{"id": i["id"], "status": i["status"], "text": i["text"]} for i in active[:OPEN_SHOWN]],
                        "done_recent": [{"id": i["id"], "text": i["text"], "evidence": i.get("evidence")} for i in finished[-DONE_SHOWN:]],
                        "done_count": len(finished)},
             "run": keeper.run_view(world),
             "cards": open_cards(studio, world)}
    text, modified = read_handoff(studio, world)
    facts["handoff"] = {"path": handoff_path(studio, world), "modified": modified, "text": text}
    return facts


def world_of(studio, vault, project):
    """A world id from a world id or a vault-relative project folder, or None."""
    worlds = studio.store.tables.get("worlds", {})
    if project in worlds:
        return project
    wanted = str(project or "").strip().strip("/")
    for world_id, record in worlds.items():
        folder = record.get("folder")
        if not folder or record.get("closed"):
            continue
        try:
            rel = Path(folder).resolve().relative_to(Path(vault).resolve()).as_posix()
        except (ValueError, OSError):
            continue
        if rel == wanted:
            return world_id
    return None


def line(host, world):
    """Where a project stands, on one line."""
    facts = project_facts(host, world)
    pm, counts, run = facts["pm"], facts["ledger"]["counts"], facts["run"]
    said = [pm["name"] + " is " + pm["state"] if pm else "no PM",
            str(sum(counts.get(k, 0) for k in ("open", "doing", "ready"))) + " open, " + str(counts.get("done", 0)) + " done"]
    if facts["ledger"]["open"]:
        said.append("next: " + facts["ledger"]["open"][0]["text"][:100])
    if (run or {}).get("on"):
        said.append("running until " + run["until"])
    if facts["cards"]:
        said.append(str(len(facts["cards"])) + " waiting for Robin")
    if facts["handoff"]["modified"]:
        said.append("handoff from " + facts["handoff"]["modified"])
    return "; ".join(said)
