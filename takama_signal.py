"""Claude Code's Stop hook: tells the host that this agent's turn has ended.

    python takama_signal.py <access file>      the file is outside every grant

It never blocks the agent: a failure is swallowed and the host's own checks catch up.
"""
from __future__ import annotations

import json
import sys
import urllib.request

TAIL_BYTES = 256 * 1024


def provider_error(transcript_path):
    """The CLI's own error reply that ended this turn, or None. Claude writes it as a synthetic assistant message;
    only the newest reply counts, so an error it recovered from is not reported."""
    try:
        with open(transcript_path, "rb") as handle:
            handle.seek(0, 2)
            handle.seek(max(0, handle.tell() - TAIL_BYTES))
            lines = handle.read().decode("utf-8", "replace").splitlines()
    except (OSError, TypeError):
        return None
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if entry.get("type") != "assistant":
            continue
        message = entry.get("message") or {}
        if not (entry.get("isApiErrorMessage") or message.get("model") == "<synthetic>"):
            return None
        text = " ".join(block.get("text", "") for block in message.get("content") or []
                        if isinstance(block, dict) and block.get("type") == "text").strip()
        return (text or "provider error")[:200]
    return None


def main(argv, stdin=sys.stdin):
    """Report the turn's end with its session id, so the host can drop a late signal. Prints no decision."""
    try:
        with open(argv[1], encoding="utf-8") as handle:
            config = json.load(handle)
        try:
            hook_input = json.loads(stdin.read() or "{}")
        except ValueError:
            hook_input = {}
        error = provider_error(hook_input.get("transcript_path"))
        body = {"ok": True, "error": error} if error else {"ok": True}
        if isinstance(hook_input.get("session_id"), str):
            body["session"] = hook_input["session_id"]
        request = urllib.request.Request(config["url"].rstrip("/") + "/api/signal/turn-ended",
                                         data=json.dumps(body).encode("utf-8"), method="POST",
                                         headers={"Content-Type": "application/json",
                                                  "Authorization": "Bearer " + config["token"]})
        urllib.request.urlopen(request, timeout=5).read()
    except Exception:
        pass
    print(json.dumps({}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
