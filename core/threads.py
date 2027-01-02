"""Conversations: one append-only Markdown file each, mirrored from the store.

The host is the only writer. Everyone reads the store's copy; the file is for people and other programs.
Layout: ``<project folder>/TAKAMA/threads/YYYY-MM-DD - <slug>.md``.
"""
from __future__ import annotations

import hashlib
import os
import re
import threading
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path

from core import messaging

MARKER = re.compile(r"^<!-- takama:msg id=(evt_[A-Za-z0-9_-]+) -->$", re.M)
SLUG = re.compile(r"[^a-z0-9]+")
# What an entry may carry besides its text, and what a room keeps on its record.
EXTRA_FIELDS = {
    "options", "choice", "option_takes", "take",          # a question, its options and the owner's pick
    "needs", "idea", "attachments", "about", "reason",    # a report: what it asks for, suggests and shows
    "receipts", "cause", "hop", "request",                # delivery and launches
    "standing", "close_world", "run_request",             # cards that ask the owner to approve something
    "worker_card", "signal", "digest",                    # cards the host raises by itself
    "settles"}                                            # an agent's own line that takes back what it asked
ROOM_FIELDS = {"room", "lead", "paused", "title",
               "mode", "round", "loop"}                   # the last three: only on older rooms


def slugify(title):
    return SLUG.sub("-", title.lower()).strip("-")[:60] or "thread"


def escape(body):
    """The body with comment marks escaped, so no message can forge an entry."""
    return body.replace("<!--", "&lt;!--").replace("-->", "--&gt;")


NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


def conversation_folder(world_folder):
    """``<world folder>/TAKAMA/threads``, made as plain folders; refuses a link. Makes ``TAKAMA/held`` too, because a
    sandbox can only close a folder that exists."""
    folder = Path(world_folder)
    for part in (folder / "TAKAMA", folder / "TAKAMA" / "threads", folder / "TAKAMA" / "held"):
        if part.is_symlink() or (part.exists() and not part.is_dir()):
            raise ValueError(str(part) + " is not a plain folder; TAKAMA does not write conversations there")
        part.mkdir(exist_ok=True)
    return folder / "TAKAMA" / "threads"


def _digest(*parts):
    """[size and digest after each part], for a file made of ``parts``."""
    total, size, out = hashlib.sha256(), 0, []
    for part in parts:
        total.update(part)
        size += len(part)
        out.append({"size": size, "sha256": total.hexdigest()})
    return out


def _parse(content):
    """{entry id: text} from a thread file's content."""
    parts, texts = MARKER.split(content), {}
    for i in range(1, len(parts) - 1, 2):
        block = parts[i + 1].strip("\n")
        texts[parts[i]] = block.split("\n\n", 1)[1].strip() if "\n\n" in block else ""
    return texts


def _safe_read(record):
    """The file's bytes, or None unless it is still a plain file in the folder it was made in, reached by no link."""
    path = Path(record["path"])
    try:
        if path.parent.is_symlink() or path.parent.parent.is_symlink():
            return None
        if record.get("folder_real") and os.path.realpath(path.parent) != record["folder_real"]:
            return None
        handle = os.open(path, os.O_RDONLY | NOFOLLOW)
    except OSError:
        return None
    with os.fdopen(handle, "rb") as source:
        return source.read()


class ThreadBook:
    """Every conversation: its record, its entries and its Markdown file."""

    def __init__(self, store, *, names=None, clock=None):
        self.store = store
        self.names = names or {}   # agent id -> display name
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.lock = threading.Lock()
        self.warn = None           # (thread record, problem) -> None, when a file was changed by someone else
        self._index_lock = threading.Lock()
        self._indexed, self._count, self._by_thread, self._answers, self._by_kind = None, 0, {}, {}, {}

    def _table(self, name):
        return self.store.tables.get(name, {})

    def _index(self):
        """The entries table, after adding what is new in it to ``_by_thread``, ``_answers`` and ``_by_kind`` (entry ids)."""
        table = self._table("thread_entries")
        with self._index_lock:
            if table is not self._indexed or len(table) < self._count:
                self._indexed, self._count, self._by_thread, self._answers, self._by_kind = table, 0, {}, {}, {}
            if len(table) > self._count:
                new = list(islice(reversed(table), len(table) - self._count))[::-1]
                self._count += len(new)
                for entry_id in new:
                    entry = table[entry_id]
                    self._by_thread.setdefault(entry["thread"], []).append(entry_id)
                    self._by_kind.setdefault(entry["kind"], []).append(entry_id)
                    if entry.get("reply_to"):
                        self._answers.setdefault(entry["reply_to"], []).append(entry_id)
        return table

    # -- threads and their members -----------------------------------------------------------------

    def thread(self, thread_id):
        return self._table("threads").get(thread_id)

    def threads_in(self, world):
        """This world's thread records, in no order."""
        return [t for t in self._table("threads").values() if t["world"] == world]

    def open(self, world, folder, title, participants, *, opened_by="host", meta=None):
        """Create a thread's file and record. ``participants`` are agent ids and "robin"; ``meta`` holds a room's fields."""
        if meta and set(meta) - ROOM_FIELDS:
            raise ValueError("thread field(s) not allowed: " + ", ".join(sorted(set(meta) - ROOM_FIELDS)))
        thread_id = messaging.new_id("evt")
        now = self.clock()
        Path(folder).mkdir(parents=True, exist_ok=True)
        directory = conversation_folder(folder)
        path = directory / (now.strftime("%Y-%m-%d") + " - " + slugify(title) + ".md")
        with self.lock:
            n = 2
            while os.path.lexists(path):
                path = path.with_name(path.stem.rsplit(" (", 1)[0] + " (" + str(n) + ").md")
                n += 1
            data = ("---\ntype: takama-thread\nthread: " + thread_id + "\nworld: " + world
                    + "\ncreated: " + now.isoformat(timespec="seconds") + "\n---\n\n# "
                    + title.replace("\n", " ") + "\n").encode("utf-8")
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | NOFOLLOW, 0o644)
            with os.fdopen(handle, "wb") as out:
                out.write(data)
            record = {"id": thread_id, "world": world, "path": str(path), "title": title,
                      "participants": sorted(set(participants)), "opened_by": opened_by,
                      "created_at": now.isoformat(), "folder_real": os.path.realpath(directory),
                      "mirror": _digest(data)[0], **(meta or {})}
            self.store.commit({"threads": {thread_id: record}})
        return record

    def join(self, thread_id, agent_id):
        record = self.thread(thread_id)
        if record and agent_id not in record["participants"]:
            record = {**record, "participants": sorted(record["participants"] + [agent_id])}
            self.store.commit({"threads": {thread_id: record}})
        return record

    def leave(self, thread_id, agent_id):
        record = self.thread(thread_id)
        if record and agent_id in record["participants"]:
            record = {**record, "participants": [p for p in record["participants"] if p != agent_id]}
            self.store.commit({"threads": {thread_id: record}})
        return record

    def update(self, thread_id, **changes):
        """Change a room's fields."""
        if set(changes) - ROOM_FIELDS:
            raise ValueError("thread field(s) not allowed: " + ", ".join(sorted(set(changes) - ROOM_FIELDS)))
        record = self.thread(thread_id)
        if record is None:
            raise KeyError("unknown thread")
        record = {**record, **changes}
        self.store.commit({"threads": {thread_id: record}})
        return record

    # -- writing -----------------------------------------------------------------------------------

    def post(self, thread_id, sender, body, *, to=None, reply_to=None, kind="message", extra=None, also=None):
        """Append one entry and return (entry, recipients); the caller notifies them.

        ``to``: None for every other participant, [] for nobody. ``extra``: fields from ``EXTRA_FIELDS``.
        ``also(entry, recipients)``: store changes saved in the same record as the entry."""
        if extra:
            bad = set(extra) - EXTRA_FIELDS
            if bad:
                raise ValueError("entry field(s) not allowed: " + ", ".join(sorted(bad)))
        recipients = self.check_post(thread_id, sender, body, to=to, reply_to=reply_to)
        record = self.thread(thread_id)
        entry_id = messaging.new_id("evt")
        now = self.clock()
        label = self.names.get(sender, sender) + (" → " + ", ".join(self.names.get(r, r) for r in recipients)
                                                  if to else "")
        text = ("\n<!-- takama:msg id=" + entry_id + " -->\n**" + escape(label) + "** · "
                + now.strftime("%Y-%m-%d %H:%M") + (" · reply" if reply_to else "") + "\n\n"
                + escape(body.strip()) + "\n")
        with self.lock:
            record = self.thread(thread_id)
            self._index()
            seq = len(self._by_thread.get(thread_id, ())) + 1
            entry = {"id": entry_id, "thread": thread_id, "seq": seq, "from": sender, "to": recipients,
                     "kind": kind, "reply_to": reply_to, "at": now.isoformat(), **(extra or {}),
                     "text": escape(body.strip())}
            mirror = self._mirror_append(record, text.encode("utf-8"))
            changes = {"thread_entries": {entry_id: entry}, **(also(entry, recipients) if also else {})}
            if mirror != {k: record.get(k) for k in mirror}:
                changes.setdefault("threads", {})[thread_id] = {**record, **mirror}
            self.store.commit(changes)
        if mirror.get("mirror_problem") and mirror.get("mirror_problem") != record.get("mirror_problem") and self.warn:
            self.warn(record, mirror["mirror_problem"])
        return entry, recipients

    def check_post(self, thread_id, sender, body, *, to=None, reply_to=None):
        """The recipients ``post`` would have, or the error it would raise. Writes nothing."""
        record = self.thread(thread_id)
        if record is None:
            raise KeyError("unknown thread")
        if sender not in record["participants"]:
            raise PermissionError("not a participant in this thread")
        if not isinstance(body, str) or not 1 <= len(body.strip()) <= messaging.MAX_BODY:
            raise ValueError("message body must be 1-16000 characters")
        if reply_to is not None and reply_to not in self._table("thread_entries"):
            raise KeyError("reply_to names no entry")
        recipients = [p for p in (record["participants"] if to is None else to) if p != sender]
        if any(r not in record["participants"] for r in recipients):
            raise PermissionError("recipient is not in this thread")
        return recipients

    def _mirror_append(self, record, data):
        """Append to the Markdown file and return the record's new ``mirror`` (size, digest) and ``mirror_problem``.

        A file moved or replaced by a link is never written; one changed by someone else is written and marked."""
        path = Path(record["path"])
        problem = record.get("mirror_problem")
        try:
            folder_ok = (not path.parent.is_symlink() and not path.parent.parent.is_symlink()
                         and os.path.realpath(path.parent) == record.get("folder_real", os.path.realpath(path.parent)))
            if not folder_ok:
                raise OSError("its folder was moved or replaced by a link")
            handle = os.open(path, os.O_RDWR | os.O_APPEND | NOFOLLOW)
        except OSError as exc:
            return {"mirror": record.get("mirror"), "mirror_problem": "TAKAMA stopped writing the file: "
                    + (str(exc.args[0]) if exc.args and isinstance(exc.args[0], str) else "it is missing or a link")}
        with os.fdopen(handle, "r+b") as handle:
            before, after = _digest(handle.read(), data)
            expected = record.get("mirror")
            if expected is not None and before != expected:
                problem = "the file was changed outside TAKAMA; TAKAMA's own copy is unchanged"
            handle.write(data)
        result = {"mirror": None if record.get("adopt_deferred") else after}
        if problem:
            result["mirror_problem"] = problem
        return result

    # -- reading -----------------------------------------------------------------------------------

    def entries(self, thread_id):
        table = self._index()
        return sorted((table[i] for i in list(self._by_thread.get(thread_id, ()))), key=lambda e: e["seq"])

    def of_kind(self, kind):
        """Every entry of one kind (``report``, ``decision``…), in the order they were posted."""
        table = self._index()
        return [table[i] for i in list(self._by_kind.get(kind, ()))]

    def replies_to(self, entry_id):
        table = self._index()
        return [table[i] for i in list(self._answers.get(entry_id, ()))]

    def taken_back(self, entry_id):
        """Whether the agent that asked this no longer needs the answer (``Studio.take_back``)."""
        return any(r.get("settles") for r in self.replies_to(entry_id))

    def read(self, thread_id, *, since=None, reader=None):
        """Entries after ``since`` with their text. A ``reader`` must be a participant."""
        record = self.thread(thread_id)
        if record is None:
            raise KeyError("unknown thread")
        if reader is not None and reader not in record["participants"]:
            raise PermissionError("not a participant in this thread")
        texts = self._stored(record)
        out, seen = [], since is None
        for entry in self.entries(thread_id):
            if seen:
                out.append({**entry, "from_name": self.names.get(entry["from"], entry["from"]),
                            "text": texts.get(entry["id"], "")})
            elif entry["id"] == since:
                seen = True
        return out

    def texts(self, thread_id):
        """{entry id: text} for one thread."""
        return self._stored(self.thread(thread_id))

    def _stored(self, record):
        """{entry id: text}. An entry without stored text takes it from the file, only while ``adopt`` has not refused it."""
        entries = self.entries(record["id"])
        texts = {e["id"]: e["text"] for e in entries if "text" in e}
        if len(texts) < len(entries) and record.get("mirror") is None and not record.get("mirror_problem"):
            data = _safe_read(record)
            old = _parse(data.decode("utf-8", "replace")) if data is not None else {}
            texts = {**{e["id"]: old.get(e["id"], "") for e in entries}, **texts}
        return texts

    # -- older conversations -----------------------------------------------------------------------

    def adopt(self, defer_worlds=()):
        """Store the text of entries written before the store kept it, from one safe read of each file.

        Runs once at start, before any agent. A file that cannot be read safely is marked and never trusted; threads
        in ``defer_worlds`` wait for the next start."""
        with self.lock:
            for record in list(self._table("threads").values()):
                if record.get("mirror") is not None or (record.get("mirror_problem") and not record.get("adopt_deferred")):
                    continue
                base = {k: v for k, v in record.items() if k not in ("mirror_problem", "adopt_deferred")}
                if record.get("world") in set(defer_worlds):
                    self.store.commit({"threads": {record["id"]: {
                        **base, "adopt_deferred": True,
                        "mirror_problem": "not adopted yet: an older agent session in this project would not stop"}}})
                    continue
                data = _safe_read(record)
                if data is None:
                    self.store.commit({"threads": {record["id"]: {
                        **base, "mirror_problem": "TAKAMA could not adopt the file (missing, moved or a link); "
                                                  "its older messages keep no text"}}})
                    continue
                texts = _parse(data.decode("utf-8", "replace"))
                legacy = {e["id"]: {**e, "text": texts.get(e["id"], "")}
                          for e in self.entries(record["id"]) if "text" not in e}
                self.store.commit({"threads": {record["id"]: {**base, "mirror": _digest(data)[0],
                                                              "folder_real": os.path.realpath(Path(record["path"]).parent)}},
                                   **({"thread_entries": legacy} if legacy else {})})
