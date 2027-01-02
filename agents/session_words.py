"""The words an agent wrote while it worked, from its CLI's own session log on this Mac.

Only Hotaru's are read (resident_trail.py), and only the owner's page shows them. Claude and Codex keep a log of lines, and his
Hermes a database; another brand gives nothing.
"""
from datetime import datetime
import json
import os

from agents import context_fill
from agents import hermes_box

MOST = 8_000_000  # bytes read at once
SAID = 1500  # characters kept of one piece


def log(agent, *, claude_root=None, codex_root=None):
    """The log of the agent's current session, or None. Hermes keeps one record of all of them."""
    if agent.get("provider") == hermes_box.NAME and agent.get("flags"):
        return hermes_box.record(hermes_box.box_of(agent))
    if not agent.get("session"):
        return None
    if agent.get("provider") == "claude" and agent.get("cwd"):
        return context_fill.claude_log(agent["cwd"], agent["session"], claude_root)
    return context_fill.codex_log(agent["session"], codex_root) if agent.get("provider") == "codex" else None


def _pieces(event):
    """``(kind, text)`` of each piece of an agent's own writing in one line of a log."""
    if event.get("type") == "assistant" and not event.get("isSidechain"):
        message = event.get("message") or {}
        if message.get("model") != "<synthetic>":
            for part in message.get("content") or ():
                if part.get("type") in ("text", "thinking"):
                    yield "said" if part["type"] == "text" else "thinking", part.get(part["type"])
    payload = event.get("payload") or {}
    if event.get("type") == "response_item":
        if payload.get("type") == "message" and payload.get("role") == "assistant":
            yield "said", "\n\n".join(part.get("text") or "" for part in payload.get("content") or ())
        elif payload.get("type") == "reasoning":
            yield "thinking", "\n\n".join(part.get("text") or "" for part in payload.get("summary") or ())


def read(path, start=0):
    """``([{"kind", "what", "at"}], end)``: what was written after ``start``, and where to go on. That is a byte, the end of the
    last whole line, or in a database the last message."""
    if path.name == hermes_box.RECORD:
        words, end = hermes_box.words(path, start)
        return [{**w, "what": w["what"][:SAID]} for w in words], end
    with open(path, "rb") as f:
        start = max(start, f.seek(0, os.SEEK_END) - MOST)
        f.seek(start)
        data = f.read()
    whole, out = data.rfind(b"\n") + 1, []
    for line in data[:whole].splitlines():
        if b"assistant" not in line and b"reasoning" not in line:
            continue
        try:
            event = json.loads(line)
            at = datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00")).timestamp()
            out += [{"kind": kind, "what": text.strip()[:SAID], "at": at} for kind, text in _pieces(event) if text and text.strip()]
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return out, start + whole
