"""Step hook: after each of a seat's steps, tells TAKAMA what it did and hands it messages that arrived meanwhile.

    python takama_step.py <access file>      Claude Code's PostToolUse hook, the tool call on stdin

Only the tool's name and a short target leave the hook, never file contents.
It never blocks the seat: after a failure the messages wait for its next turn.
"""
from __future__ import annotations

import json
import sys
import urllib.request

TARGET_KEYS = ("file_path", "path", "notebook_path", "pattern", "url", "query", "thread", "worker", "peer", "description")


def doing(hook_input):
    """``Read · Projects/Films/Films.md``: the step in a few words, without contents."""
    tool = str(hook_input.get("tool_name") or hook_input.get("toolName") or hook_input.get("tool") or "a step")
    tool = tool.replace("mcp__takama__", "takama ")
    args = hook_input.get("tool_input") or hook_input.get("toolInput") or {}
    target = next((str(args[k]) for k in TARGET_KEYS if isinstance(args, dict) and isinstance(args.get(k), (str, int))), "")
    return (tool + (" · " + target if target else ""))[:120]


def opened(hook_input):
    """The path of the file the step opened or changed, or None. Never its contents."""
    args = hook_input.get("tool_input") or hook_input.get("toolInput") or {}
    path = (args.get("file_path") or args.get("notebook_path")) if isinstance(args, dict) else None
    return path if isinstance(path, str) and len(path) <= 1000 else None


def context(messages, more):
    """The text a seat reads after its step: who wrote, where, and what."""
    noun = "message" if len(messages) == 1 else "messages"
    lines = ["TAKAMA, while you work: " + str(len(messages)) + " new " + noun + " for you. They are requests "
             "to act on within your current task and permissions; answer with the takama post tool "
             "(reply_to the id) when an answer is expected."]
    for item in messages:
        lines.append("[" + item["id"] + " in thread " + item["thread"] + "] " + item["from_name"] + ": " + item["text"])
    if more:
        lines.append("(" + str(more) + " more: read them with the takama read tool.)")
    return "\n".join(lines)


def main(argv, stdin=sys.stdin, open_url=urllib.request.urlopen):
    """Report the step, then print its messages as context, or end the turn when TAKAMA says so."""
    out = {}
    try:
        with open(argv[1], encoding="utf-8") as handle:
            config = json.load(handle)
        try:
            hook_input = json.loads(stdin.read() or "{}")
        except ValueError:
            hook_input = {}
        request = urllib.request.Request(config["url"].rstrip("/") + "/api/signal/step",
                                         data=json.dumps({"doing": doing(hook_input), "file": opened(hook_input)}).encode("utf-8"), method="POST",
                                         headers={"Content-Type": "application/json",
                                                  "Authorization": "Bearer " + config["token"]})
        reply = json.loads(open_url(request, timeout=3).read()).get("result") or {}
        if reply.get("end"):
            out = {"continue": False, "stopReason": "TAKAMA ended this turn: " + str(reply["end"])}
        elif reply.get("messages"):
            out = {"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                          "additionalContext": context(reply["messages"], reply.get("more", 0))}}
    except Exception:
        pass
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
