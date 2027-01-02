"""How full an agent's context is after a turn, from its CLI's own session log.

Past ``ROLLOVER`` a seat rests, and its next message starts a fresh session from its handoff file.
Only token counts are read, never message text. Claude's log names no window size, so the caller may pass one.
Hotaru's Hermes counts its own (``hermes_box.py``). A text-only Hermes and Gemini report nothing.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from agents import hermes_box

ROLLOVER = 0.66
# At this fill the seat is asked for its handoff; it rests once that changed, or after this long idle.
HANDOFF_ASK = 0.60
HANDOFF_WAIT = 300
CLAUDE_WINDOW = 200_000
TAIL = 400_000  # bytes read from the end of a log


def _tail_lines(path):
    with open(path, "rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        handle.seek(max(0, size - TAIL))
        lines = handle.read().decode("utf-8", "replace").splitlines()
    return lines[1:] if size > TAIL else lines


def claude_log(cwd, session, root=None):
    """The file Claude Code keeps of a session, or None."""
    folder = (Path(root) if root else Path.home() / ".claude" / "projects") / re.sub(r"[^A-Za-z0-9]", "-", str(cwd))
    return next(iter(sorted(folder.glob(session + "*.jsonl"))), None)


def codex_log(session, root=None):
    """The newest file Codex keeps of a thread, or None."""
    paths = sorted((Path(root) if root else Path.home() / ".codex" / "sessions").glob("*/*/*/rollout-*" + session + ".jsonl"))
    return paths[-1] if paths else None


def claude(cwd, session, *, root=None, window=CLAUDE_WINDOW):
    """(tokens, window) of a Claude session's newest reply, or None."""
    path = claude_log(cwd, session, root)
    if path is None:
        return None
    for line in reversed(_tail_lines(path)):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") != "assistant" or event.get("isSidechain"):
            continue
        message = event.get("message") or {}
        if message.get("model") == "<synthetic>":
            continue
        usage = message.get("usage") or {}
        tokens = sum(int(usage.get(key) or 0) for key in
                     ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"))
        if tokens:
            return tokens, window
    return None


def codex(session, *, root=None):
    """(tokens, window) of a Codex thread's newest reply, or None."""
    path = codex_log(session, root)
    if path is None:
        return None
    for line in reversed(_tail_lines(path)):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        payload = event.get("payload") or {}
        if event.get("type") == "event_msg" and payload.get("type") == "token_count":
            info = payload.get("info") or {}
            tokens = (info.get("last_token_usage") or {}).get("total_tokens")
            window = info.get("model_context_window")
            if tokens and window:
                return int(tokens), int(window)
    return None


def fill(agent, *, claude_root=None, codex_root=None):
    """(tokens, window) of a seat's newest turn, or None when its CLI reports nothing usable."""
    if not agent.get("session"):
        return None
    try:
        if agent.get("provider") == "claude" and agent.get("cwd"):
            return claude(agent["cwd"], agent["session"], root=claude_root)
        if agent.get("provider") == "codex":
            return codex(agent["session"], root=codex_root)
        if agent.get("provider") == hermes_box.NAME:
            return hermes_box.fill(hermes_box.box_of(agent))
    except OSError:
        return None
    return None
