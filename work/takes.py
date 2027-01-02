"""Takes: the outputs agents report, their numbers, what they came from, and the ones the owner picks.

Labels follow the order made in a project: 1, 2, 3. A take that revises exactly one other branches from it: 14A, 14B.
Only what an agent reports counts, through ``revises`` or words like "revises take 14"; nothing is guessed.
Stored in ``takes``, with ``take_paths`` from file to take. Older records may have ``shared``, a copy that can be opened.
"""
from __future__ import annotations

import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

from core import kits
from core import messaging

IMAGE = (".png", ".jpg", ".jpeg", ".webp", ".gif")
VIDEO = (".mp4", ".mov", ".webm")
MAX_PROMPT = 600
REVISES = re.compile(r"\b(?:revis(?:es|ing)|revision of|reworks?|builds? on|from)\s+takes?\s+((?:\d+[A-Z]*)(?:\s*(?:,|and|&)\s*\d+[A-Z]*)*)",
                     re.I)
LABEL = re.compile(r"\d+[A-Z]*")
MAX_REASON = 1000
MAX_SETTLED = 8


def kind_of(path):
    ext = os.path.splitext(path)[1].lower()
    return "image" if ext in IMAGE else "video" if ext in VIDEO else "file"


def _now():
    return datetime.now(timezone.utc).isoformat()


class TakeBook:
    """The takes tables. Only the host writes them."""
    def __init__(self, store, vault):
        self.store, self.vault = store, Path(vault) if vault is not None else None
        self._lock = threading.Lock()

    # -- reading -----------------------------------------------------------------------------------

    def all(self):
        return self.store.tables.get("takes", {})

    def get(self, take_id):
        return self.all().get(take_id)

    def for_path(self, path):
        take_id = self.store.tables.get("take_paths", {}).get(path)
        return self.get(take_id) if take_id else None

    def by_label(self, world, label):
        for take in self.all().values():
            if take["world"] == world and take["label"] == label.upper():
                return take
        return None

    def in_world(self, world):
        return sorted((t for t in self.all().values() if t["world"] == world), key=lambda t: t["seq"])

    def lineage(self, take):
        """``{parents, children}`` of a take, as short views."""
        takes = self.all()
        parents = [takes[p] for p in take.get("parents") or [] if p in takes]
        children = sorted((t for t in takes.values() if take["id"] in (t.get("parents") or [])), key=lambda t: t["seq"])
        return {"parents": [_short(t) for t in parents], "children": [_short(t) for t in children]}

    # -- writing -----------------------------------------------------------------------------------

    def record(self, *, world, maker, files, entry, thread, text="", revises=None, cost=None):
        """Record a take for each new file in ``files`` and return the records. A ``.md`` beside an image is its prompt note, not
        a take. ``cost()``, called only when something is new, gives the tokens to split among them."""
        if not world or not files:
            return []
        files = [f for f in files if isinstance(f, str) and f]
        stems = {os.path.splitext(f)[0] for f in files if kind_of(f) != "file"}
        outputs = [f for f in files if not (f.endswith(".md") and os.path.splitext(f)[0] in stems)]
        with self._lock:
            known = self.store.tables.get("take_paths", {})
            outputs = [f for f in outputs if f not in known]
            if not outputs:
                return []
            parents = self._parents(world, text, revises)
            seq = self.store.tables.get("settings", {}).get("take_seq", 0)
            counters = dict(self.store.tables.get("settings", {}).get("take_numbers") or {})
            made, changes, paths = [], {}, {}
            cost = cost() if callable(cost) else cost
            for index, path in enumerate(outputs):
                seq += 1
                label = self._label(world, parents, counters, made)
                note = os.path.splitext(path)[0] + ".md"
                note = note if note in files else None
                tool, prompt = self._note(note) if note else (None, None)
                record = {"id": messaging.new_id("tk"), "seq": seq, "label": label, "world": world, "path": path,
                          "kind": kind_of(path), "note": note,
                          "maker": maker["id"], "maker_name": maker.get("name"), "provider": maker.get("provider"),
                          "model": maker.get("model"), "kit": tool, "prompt": prompt,
                          "entry": entry, "thread": thread,
                          "parents": [p["id"] for p in parents], "status": "open", "at": _now(),
                          "cost": {key: cost[key] // len(outputs) + (cost[key] % len(outputs) if index == 0 else 0)
                                   for key in ("tokens", "cached")} if cost else None}
                made.append(record)
                changes[record["id"]] = record
                paths[path] = record["id"]
            self.store.commit({"takes": changes, "take_paths": paths,
                               "settings": {"take_seq": seq, "take_numbers": counters}})
        return made

    def pick(self, take_id, reason=None, *, entry=None):
        """The owner picks a take."""
        with self._lock:
            take = self.get(take_id)
            if take is None:
                raise KeyError(take_id)
            reason = " ".join(str(reason).split())[:MAX_REASON] if isinstance(reason, str) and reason.strip() else None
            record = {**take, "status": "picked", "reason": reason, "picked_at": _now(), "pick_entry": entry}
            self.store.commit({"takes": {take_id: record}})
        return record

    def settled(self, world):
        """The owner's latest picks in a project, newest first, for the brief of every agent that starts there."""
        picked = [t for t in self.all().values() if t["world"] == world and t.get("status") == "picked"]
        return sorted(picked, key=lambda t: t.get("picked_at") or "", reverse=True)[:MAX_SETTLED]

    def _parents(self, world, text, revises):
        """The takes named in ``revises`` or in the text."""
        labels = []
        for item in revises or []:
            if isinstance(item, str):
                named = self.for_path(item)
                labels += [named["label"]] if named else LABEL.findall(item.upper())
        for match in REVISES.finditer(text or ""):
            labels += LABEL.findall(match.group(1).upper())
        found = []
        for label in labels:
            take = self.by_label(world, label)
            if take is not None and take not in found:
                found.append(take)
        return found

    def _label(self, world, parents, counters, made):
        """The next label: a letter on the one parent, else the project's next number."""
        if len(parents) == 1:
            family = LABEL.match(parents[0]["label"]).group(0).rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
            used = {t["label"] for t in list(self.all().values()) + made if t["world"] == world}
            for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
                if family + letter not in used:
                    return family + letter
        counters[world] = counters.get(world, 0) + 1
        return str(counters[world])

    def _note(self, note):
        """(tool, prompt) from a take-NN.md note: its "- Tool:" line and its "## Prompt" section."""
        if self.vault is None:
            return None, None
        data = kits.read_regular(self.vault, note, 200_000)
        if data is None:
            return None, None
        text = data.decode("utf-8", "replace")
        tool = next((line[len("- Tool: "):].strip() for line in text.splitlines() if line.startswith("- Tool: ")), None)
        _, _, after = text.partition("## Prompt")
        prompt = " ".join(after.split())[:MAX_PROMPT] or None
        return (tool[:120] if tool else None), prompt


def _short(take):
    return {"id": take["id"], "label": take["label"], "path": take.get("shared") or take["path"],
            "maker_name": take.get("maker_name"), "status": take.get("status")}


def view(book, take):
    """A take as the page shows it, with its lineage."""
    if take is None:
        return None
    out = {k: take.get(k) for k in ("id", "label", "kind", "maker", "maker_name", "provider", "model", "kit", "prompt",
                                    "status", "reason", "picked_at", "at")}
    out.update(world=take["world"], path=take.get("shared") or take["path"], **book.lineage(take))
    return out
