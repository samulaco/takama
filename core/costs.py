"""What a take cost: the tokens its maker's session used since that maker's previous take.

Read from the CLI's own session log; only the usage numbers are kept, never message text.
Claude and Codex report tokens. Hermes is counted in calls (``HermesCalls``). Gemini reports nothing.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path

MAX_LOG = 64 * 1024 * 1024  # bytes; a larger log is not read


# -- tokens per session ----------------------------------------------------------------------------

def _lines(path, holding):
    """The lines of a log that hold these bytes, so the rest need no parsing."""
    if path.stat().st_size > MAX_LOG:
        return
    with open(path, "rb") as handle:
        for raw in handle:
            if holding in raw:
                yield raw.decode("utf-8", "replace")


def _claude_usages(cwd, session, root=None):
    """The usage of each of the session's own messages, in the order they were written. A streamed message repeats its own."""
    root = Path(root) if root else Path.home() / ".claude" / "projects"
    folder = root / re.sub(r"[^A-Za-z0-9]", "-", str(cwd))
    path = next(iter(sorted(folder.glob(session + "*.jsonl"))), None)
    usage_by_message = {}
    for line in _lines(path, b'"assistant"') if path is not None else ():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") != "assistant" or event.get("isSidechain"):
            continue
        message = event.get("message") or {}
        if message.get("model") == "<synthetic>" or not message.get("usage"):
            continue
        usage_by_message[message.get("id") or event.get("uuid")] = message["usage"]
    return list(usage_by_message.values())


def claude_total(cwd, session, *, root=None):
    """{tokens, cached} so far, or None."""
    usages = _claude_usages(cwd, session, root)
    if not usages:
        return None
    tokens = sum(int(u.get(k) or 0) for u in usages for k in ("input_tokens", "cache_creation_input_tokens", "output_tokens"))
    return {"tokens": tokens, "cached": sum(int(u.get("cache_read_input_tokens") or 0) for u in usages)}


def codex_total(session, *, root=None):
    """{tokens, cached} so far, or None. Codex's total includes cached input, so that is taken out."""
    root = Path(root) if root else Path.home() / ".codex" / "sessions"
    paths = sorted(root.glob("*/*/*/rollout-*" + session + ".jsonl"))
    if not paths:
        return None
    total = None
    for line in _lines(paths[-1], b'"token_count"'):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        payload = event.get("payload") or {}
        if event.get("type") == "event_msg" and payload.get("type") == "token_count":
            usage = (payload.get("info") or {}).get("total_token_usage") or {}
            if usage.get("total_tokens"):
                cached = int(usage.get("cached_input_tokens") or 0)
                total = {"tokens": max(0, int(usage["total_tokens"]) - cached), "cached": cached}
    return total


def session_total(agent, *, claude_root=None, codex_root=None):
    """{tokens, cached, session} so far in the seat's current session, or None when its CLI reports none."""
    session = agent.get("session")
    if not session:
        return None
    try:
        if agent.get("provider") == "claude" and agent.get("cwd"):
            total = claude_total(agent["cwd"], session, root=claude_root)
        elif agent.get("provider") == "codex":
            total = codex_total(session, root=codex_root)
        else:
            return None
    except OSError:
        return None
    return {**total, "session": session} if total else None


CLAUDE_WINDOW = 200_000
CLAUDE_LONG_WINDOW = 1_000_000


def session_context(agent, *, claude_root=None, codex_root=None):
    """How full the seat's conversation is now: ``{used, window}`` in tokens, ``window`` None when unknown; or None when its
    CLI reports nothing. Claude's last message says what it read and wrote; Codex's log says both numbers itself."""
    session = agent.get("session")
    if not session:
        return None
    try:
        if agent.get("provider") == "claude" and agent.get("cwd"):
            usages = _claude_usages(agent["cwd"], session, claude_root)
            if not usages:
                return None
            used = sum(int(usages[-1].get(k) or 0) for k in
                       ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"))
            long = "1m" in str(agent.get("model") or "").lower() or used > CLAUDE_WINDOW
            return {"used": used, "window": CLAUDE_LONG_WINDOW if long else CLAUDE_WINDOW}
        if agent.get("provider") == "codex":
            root = Path(codex_root) if codex_root else Path.home() / ".codex" / "sessions"
            paths, found = sorted(root.glob("*/*/*/rollout-*" + session + ".jsonl")), None
            for line in _lines(paths[-1], b'"token_count"') if paths else ():
                try:
                    info = ((json.loads(line).get("payload") or {}).get("info") or {})
                except ValueError:
                    continue
                last = (info.get("last_token_usage") or {}).get("total_tokens")
                if last:
                    found = {"used": int(last), "window": int(info["model_context_window"]) if info.get("model_context_window") else None}
            return found
    except OSError:
        return None
    return None


def since(meter, total):
    """Tokens used since the meter's last reading; the whole total when the session changed."""
    if total is None:
        return None
    if meter and meter.get("session") == total["session"]:
        return {"tokens": max(0, total["tokens"] - meter["tokens"]), "cached": max(0, total["cached"] - meter["cached"])}
    return {"tokens": total["tokens"], "cached": total["cached"]}


# -- Hermes calls ----------------------------------------------------------------------------------

HERMES_CALLS_PER_TASK = 3
HERMES_CALLS_PER_DAY = 12
HERMES_KEEP_DAYS = 7
HERMES_CALLS_FILE = Path.home() / "Library" / "Application Support" / "TAKAMA" / "v4" / "hermes-calls.json"
NO_TASK = "outside a round"  # this bucket's name in the shared file


def task(name):
    """The bucket a Hermes seat's calls count in, the same at its start and at every delivery."""
    return "task:" + str(name)


class CapReached(Exception):
    """A Hermes call was refused before any process started. The message is one plain sentence."""


def _today():
    return time.strftime("%Y-%m-%d")


class HermesCalls:
    """Counts Hermes calls per task, day and session in one file that every host on this Mac shares.
    A call counts before its process starts. A file that cannot be read refuses every call."""

    def __init__(self, path=None, *, per_task=None, per_day=None, today=_today):
        self.path = Path(path) if path else HERMES_CALLS_FILE
        self.per_task = HERMES_CALLS_PER_TASK if per_task is None else per_task
        self.per_day = HERMES_CALLS_PER_DAY if per_day is None else per_day
        self.today = today
        self._lock = threading.Lock()

    def _read(self):
        """The counts. ``rounds`` is the task table; the saved file keeps that name."""
        if not self.path.exists():
            return {"days": {}, "rounds": {}, "sessions": {}}
        if self.path.is_symlink() or not self.path.is_file():
            raise CapReached("Hermes's call count is not a plain file, so Hermes is not used until the owner "
                             "looks at " + str(self.path) + ".")
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not all(isinstance(data.get(k), dict) for k in ("days", "rounds", "sessions")):
                raise ValueError
            return data
        except (OSError, ValueError, AttributeError):
            raise CapReached("Hermes's call count could not be read, so Hermes is not used until the owner "
                             "looks at " + str(self.path) + ".")

    def _write(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".hermes-calls-", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=1, sort_keys=True)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def _prune(self, data, day):
        try:
            cutoff = (datetime.date.fromisoformat(day) - datetime.timedelta(days=HERMES_KEEP_DAYS)).isoformat()
        except ValueError:
            return
        data["days"] = {d: n for d, n in data["days"].items() if d >= cutoff}
        for table in ("rounds", "sessions"):
            data[table] = {k: v for k, v in data[table].items() if isinstance(v, dict) and v.get("day", "") >= cutoff}

    def take(self, task_id=None, session=None):
        """Count one call, or raise ``CapReached`` and count nothing. Without a task: one bucket a day, same cap."""
        day = self.today()
        key = str(task_id) if task_id else NO_TASK + " " + day
        with self._lock:
            data = self._read()
            if int(data["days"].get(day, 0)) >= self.per_day:
                raise CapReached("Hermes has used its " + str(self.per_day) + " calls for today.")
            bucket = data["rounds"].get(key) or {}
            used = int(bucket.get("calls", 0))
            if used >= self.per_task:
                raise CapReached("Hermes has used its " + str(self.per_task) + " calls "
                                 + ("for this task." if task_id else "outside a task today."))
            data["days"][day] = int(data["days"].get(day, 0)) + 1
            data["rounds"][key] = {"calls": used + 1, "day": bucket.get("day", day)}
            if session:
                seat = data["sessions"].get(str(session)) or {}
                data["sessions"][str(session)] = {"calls": int(seat.get("calls", 0)) + 1, "day": day}
            self._prune(data, day)
            self._write(data)
            return used + 1

    def counts(self, task_id=None, session=None):
        """{task, day, session} calls so far. Raises ``CapReached`` on a bad file."""
        day = self.today()
        key = str(task_id) if task_id else NO_TASK + " " + day
        with self._lock:
            data = self._read()
        return {"task": int((data["rounds"].get(key) or {}).get("calls", 0)), "day": int(data["days"].get(day, 0)),
                "session": int((data["sessions"].get(str(session)) or {}).get("calls", 0)) if session else 0}


def short(tokens):
    """12345 → "12k", 1234567 → "1.2M"."""
    if tokens is None:
        return None
    if tokens >= 1_000_000:
        return ("%.1fM" % (tokens / 1_000_000)).replace(".0M", "M")
    if tokens >= 1_000:
        return str(round(tokens / 1_000)) + "k"
    return str(tokens)
