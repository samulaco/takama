"""Claude's edit check: allows an edit only inside the agent's writable folders.

Claude runs ``python scope_hook.py <scope file>`` before each edit, with the tool call as JSON on stdin. Anything it
cannot read or understand is refused. ``grants.write_scope_file`` writes the scope file.
"""
from __future__ import annotations

import json
import sys

from core import write_scope


def decide(scope_file, request):
    try:
        with open(scope_file, encoding="utf-8") as handle:
            scope = write_scope.WriteScope.from_description(json.load(handle))
    except (OSError, ValueError, KeyError) as exc:
        return "deny", "TAKAMA scope unavailable: " + type(exc).__name__
    if not isinstance(request, dict):
        return "deny", "malformed tool request"
    decision, reason = write_scope.claude_decision(scope, request.get("tool_name"), request.get("tool_input"))
    return ("allow", None) if decision == "allow" else ("deny", reason or "outside the TAKAMA grant")


def main(argv, stdin):
    try:
        request = json.load(stdin)
    except ValueError:
        request = None
    decision, reason = decide(argv[1] if len(argv) > 1 else "", request)
    output = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision}}
    if reason:
        output["hookSpecificOutput"]["permissionDecisionReason"] = reason
    print(json.dumps(output))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, __file__.rsplit("/", 1)[0])
    sys.exit(main(sys.argv, sys.stdin))
