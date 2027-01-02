"""What agents left open between them, gathered for the owner's inbox: suggestions, doubts and differences nobody settled.

It only reads, and never lights the inbox by itself.
"""
from __future__ import annotations

from tables import agreements
from tables import commons
from tables import spatial

SHOWN = 24


def _short(text):
    text = " ".join((text or "").split())
    return text if len(text) <= 160 else text[:159].rstrip() + "…"


def view(studio, questions=None):
    t = studio.store.tables
    names = {k: a["name"] for k, a in studio.agents().items()}
    out = []

    def add(kind, world, by, name, text, about="", at="", **where):
        out.append({"kind": kind, "world": world, "agent": by, "name": names.get(by) or name or "An agent",
                    "text": _short(text), "about": _short(about), "at": at, **where})
    for world, w in t.get("worlds", {}).items():
        if not w or w.get("closed"):
            continue
        for a in agreements._of(t, world):
            if a["state"] == "suggested":
                add("suggests", world, a["by"], a["name"], a["text"], a["why"], a["at"], id=a["id"])
            elif a["state"] == "stands":
                for d in agreements._open(a):
                    add("doubts", world, d["by"], d["name"], d["why"], a["text"], d["at"], id=a["id"])
        for c in spatial._canvases(t, world):
            if c.get("closed"):
                continue
            rev = spatial._head(t, c["id"])
            nodes = spatial._board(t, c["id"], rev)
            by_id = {n["id"]: n for n in nodes}
            for n in nodes:
                if n["kind"] == "callout" and n.get("stance") == "differs" and n.get("by") and not n.get("settled"):
                    on = by_id.get((n.get("anchor") or {}).get("id"), {})
                    add("differs", world, n["by"], "", n.get("text"), on.get("title") or on.get("text") or "",
                        spatial._frame(t, c["id"], rev)["at"] if rev else "", id=n["id"], board=c["id"])
    for p in commons._all(t).values():
        for r in commons.open_differences(p):
            if r["by"] != "robin":
                add("commons", r["world"], r["by"], r["name"], r["text"], p["title"], r["at"], id=p["id"])
    for q in questions.between() if questions is not None else []:
        add("asked", q["world"], q["agent"], q["name"], q["text"], q["asked"], q["at"], id=q["id"], thread=q["thread"])
    out.sort(key=lambda x: x["at"], reverse=True)
    return {"items": out[:SHOWN], "more": max(0, len(out) - SHOWN)}
