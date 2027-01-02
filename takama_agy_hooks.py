"""Hooks for a Gemini (agy) seat, run by agy from the seat's workspace plugin.

``gate <config>``, before each tool: allows only ``TOOLS``, inside the seat's folders. Without an answer it denies.
``inbox <config>``, before each model call: adds new messages from the owner and the crew. On a failure it adds none.
``<config>`` holds {url, token, read, write, agents}. The sandbox around agy is the hard boundary, this the second.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request

import takama_step

# Tool -> (read or write, arguments that hold paths, arguments that hold text). Anything else is refused.
READ, WRITE = "read", "write"
TOOLS = {
    "read_file": (READ, {"Path", "AbsolutePath", "FilePath"}, set()),
    "view_file": (READ, {"Path", "AbsolutePath", "FilePath"}, set()),
    "list_dir": (READ, {"Path", "DirectoryPath", "SearchPath"}, set()),
    "write_file": (WRITE, {"Path", "TargetFile"}, {"Content", "CodeContent", "Description", "Instruction"}),
    "write_to_file": (WRITE, {"Path", "TargetFile"}, {"Content", "CodeContent", "Description", "Instruction"}),
    "replace_file_content": (WRITE, {"Path", "TargetFile"}, {"TargetContent", "ReplacementContent", "Description",
                                                            "Instruction", "ReplacementChunks"}),
    "multi_replace_file_content": (WRITE, {"Path", "TargetFile"}, {"Description", "Instruction", "ReplacementChunks"}),
    "generate_image": (READ, {"ImagePaths"}, {"Prompt", "ImageName", "AspectRatio"}),
    "invoke_subagent": (None, set(), {"Prompt", "Role", "TypeName"}),
    "send_message": (None, set(), {"Message"}),
    "finish": (None, set(), {"Result", "Summary", "Message"}),
    "wait": (None, set(), set()),
    "wait_5_seconds": (None, set(), set()),
}
ANY_TOOL_TEXT = {"toolSummary", "toolAction"}  # agy's own labels on any call
SUBAGENTS = {"image-generator"}  # agy's own image maker


def _inside(path, roots):
    return any(path == root or path.startswith(root.rstrip("/") + "/") for root in roots)


def _resolve(value, workspace):
    """The real path an argument names, or None for another scheme, a remote host or an unusable value."""
    if not isinstance(value, str) or not value or "\x00" in value:
        return None
    if value.startswith("file:"):
        parsed = urllib.parse.urlparse(value)
        if parsed.netloc not in ("", "localhost") or parsed.query or parsed.fragment:
            return None
        value = urllib.parse.unquote(parsed.path)
    elif "://" in value or value.startswith("~"):
        return None
    full = value if os.path.isabs(value) else os.path.join(workspace or "/nonexistent", value)
    return os.path.realpath(full)


def gate(config, request):
    """Whether a tool call may run. A refusal gives its reason, so the turn goes on."""
    call = request.get("toolCall") or {}
    name = str(call.get("name") or "")
    args = call.get("args") or {}
    if name not in TOOLS or not isinstance(args, dict):
        return {"decision": "deny", "reason": "TAKAMA: " + (name or "this tool") + " is not available to this seat"}
    kind, path_keys, text_keys = TOOLS[name]
    if name == "invoke_subagent" and args.get("TypeName") not in SUBAGENTS:
        return {"decision": "deny", "reason": "TAKAMA: only the image-generator subagent is available"}
    workspace = (request.get("workspacePaths") or [None])[0]
    allowed = [os.path.realpath(r) for r in (config["write"] if kind == WRITE else config["read"] + config["write"])]
    control = [os.path.realpath(config["agents"])] if config.get("agents") else []
    for key, value in args.items():
        if key in text_keys or key in ANY_TOOL_TEXT:
            continue
        if key in path_keys:
            values = value if isinstance(value, list) else [value]
            for item in values:
                path = _resolve(item, workspace)
                if path is None or not _inside(path, allowed):
                    return {"decision": "deny", "reason": "TAKAMA: outside this seat's folders"}
                if kind == WRITE and _inside(path, control):
                    return {"decision": "deny", "reason": "TAKAMA: the seat's own settings are not writable"}
            continue
        if isinstance(value, bool) or isinstance(value, (int, float)) or value is None:
            continue
        return {"decision": "deny", "reason": "TAKAMA: argument " + str(key)[:40] + " is not allowed for " + name}
    return {"decision": "allow"}


def _post(config, body, timeout):
    request = urllib.request.Request(config["url"].rstrip("/") + "/api/signal/step", data=json.dumps(body).encode("utf-8"),
                                     method="POST", headers={"Content-Type": "application/json",
                                                             "Authorization": "Bearer " + config["token"]})
    return json.loads(urllib.request.urlopen(request, timeout=timeout).read()).get("result") or {}


def main(argv, stdin=sys.stdin, post=_post):
    """Answer one hook call on stdout. The gate also reports the step, without taking messages."""
    mode = argv[1] if len(argv) > 1 else ""
    try:
        with open(argv[2], encoding="utf-8") as handle:
            config = json.load(handle)
        request = json.loads(stdin.read() or "{}")
    except (OSError, ValueError, IndexError):
        print(json.dumps({"decision": "deny", "reason": "TAKAMA: hook configuration unavailable"} if mode == "gate" else {}))
        return 0
    if mode == "gate":
        try:
            out = gate(config, request)
        except Exception:
            out = {"decision": "deny", "reason": "TAKAMA: malformed tool call"}
        call = request.get("toolCall") or {}
        try:
            post(config, {"doing": takama_step.doing({"tool_name": call.get("name"), "tool_input": {
                k.lower(): v for k, v in (call.get("args") or {}).items() if isinstance(v, str) and len(v) < 300}}),
                "take": False}, 2)
        except Exception:
            pass
        print(json.dumps(out))
        return 0
    out = {}
    try:
        reply = post(config, {"doing": "thinking"}, 3)
        if reply.get("messages"):
            out = {"injectSteps": [{"userMessage": takama_step.context(reply["messages"], reply.get("more", 0))
                                    .replace("answer with the takama post tool (reply_to the id)",
                                             "answer in your final reply, which TAKAMA posts for you")}]}
    except Exception:
        pass
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
