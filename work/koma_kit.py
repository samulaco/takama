"""The Koma kit: Koma's film tools, an MCP server, for one worker seat and on the owner's say only.

Koma confines nothing itself, so its whole process runs under sandbox-exec with the seat's own ``koma.sb``.
Writes: the seat's write roots, its temp folder, and Koma's home without HOME_READ_ONLY and taste.md. No network.
Reads: the home folder is closed except what node, ffmpeg and Koma need; then the seat's own vault rules apply.
On or off is read at every fresh start, from the ``seat_koma`` table or the launch card the owner approved.
"""
from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

from agents import grants
from agents import provider_registry
from core import studio_base

TABLE = "seat_koma"
KIT = "koma"
SANDBOX_EXEC = "/usr/bin/sandbox-exec"
# In Koma's home, never writable by a seat
HOME_READ_ONLY = ("engine", "src", "build", "rust")
SYSTEM_PATH = ("/usr/bin", "/bin", "/usr/sbin", "/sbin", "/opt/homebrew/bin", "/usr/local/bin")
TOOL_TIMEOUT = 900  # seconds one Codex MCP call may run

NOTE = ("Koma's film tools are on for you (an MCP server named koma: guide, film_new, assemble, look, check, "
        "render, and more). Call its guide tool first. Keep every film folder, and every render, inside your own "
        "write folder ({folder}); the server cannot write anywhere else. The takes you cut from must be files "
        "you may read. ")


def home_dir():
    return os.path.expanduser("~/Library/Application Support/Koma")


def studio_dir(vault):
    return Path(os.path.realpath(vault)) / "Projects" / "Koma" / "studio"


def allowed(role, provider):
    """Whether this seat could carry Koma: a worker on a brand whose roster entry lists the kit."""
    entry = provider_registry.registry().get(provider) if isinstance(provider, str) else None
    return role == "worker" and entry is not None and KIT in (entry.get("kits") or [])


def refusal(role, provider, grant=True):
    """Why this seat cannot carry Koma, or None."""
    if role != "worker":
        return "Koma's tools are for a worker seat only, never Main or a PM"
    if not allowed(role, provider):
        return "Koma's tools need a Claude or Codex worker (this brand cannot call MCP tools)"
    if not grant:
        return "Koma's tools need a folder the worker may write"
    return None


def _table(studio):
    return studio.store.tables.get(TABLE, {})


def from_card(request, record):
    """Whether the owner himself approved a launch card with Koma ticked; a charter rule's approval does not count."""
    return bool(request.get("koma")) and record.get("approved_by") == "robin"


def state(studio, agent_id):
    """Whether this seat's next fresh start carries Koma: the owner's seat menu if it was used, else the approved card."""
    agent = studio.agents().get(agent_id) or {}
    if refusal(agent.get("role"), agent.get("provider")) is not None:
        return False
    row = _table(studio).get(agent_id)
    if row is not None:
        return row.get("by") == studio_base.ROBIN and row.get("on") is True
    for record in studio.store.tables.get("launches", {}).values():
        if record.get("agent") == agent_id and from_card(record["request"], record):
            return True
    return False


def set_seat(studio, agent_id, on, *, by=studio_base.ROBIN):
    """The owner's seat menu: Koma on or off for one worker, from its next fresh start."""
    if by != studio_base.ROBIN:
        raise studio_base.ToolError("only Robin turns Koma's tools on")
    if on not in (True, False):
        raise studio_base.ToolError("on must be true or false")
    agent = studio.agents().get(agent_id) if isinstance(agent_id, str) else None
    if agent is None:
        raise studio_base.ToolError("unknown seat")
    why = refusal(agent.get("role"), agent.get("provider"), bool(agent.get("grant")))
    if why and on:
        raise studio_base.ToolError(why)
    studio.store.commit({TABLE: {agent_id: {"on": on, "by": studio_base.ROBIN,
                                            "at": datetime.now(timezone.utc).isoformat()}}})
    return {"agent": agent_id, "koma": on, "applies": "at the seat's next fresh start"}


def _tool_dirs(env_path):
    """Folders that hold node, ffmpeg and ffprobe, as found and as resolved."""
    dirs = []
    for name in ("node", "ffmpeg", "ffprobe"):
        found = shutil.which(name, path=env_path)
        if found:
            dirs += [os.path.dirname(found), os.path.dirname(os.path.realpath(found))]
    return list(dict.fromkeys(dirs))


def profile(scope, *, studio, tmp_dir, home, koma_home, tool_dirs, closed=(), own=(), hidden=()):
    """Seatbelt text for one seat's Koma server. ``scope`` is the seat's ``WriteScope``. The order of the lines matters: a later
    rule wins."""
    def paths(rule, items):
        return "(" + rule + " " + " ".join("(subpath " + grants._sb(p) + ")" for p in items) + ")"

    writable = [str(r) for r in scope.roots] + [str(tmp_dir), str(koma_home)]
    fixed = [os.path.join(koma_home, sub) for sub in HOME_READ_ONLY] + [os.path.join(koma_home, "taste.md")]
    keep = list(dict.fromkeys(scope.keep_folders() + [str(tmp_dir)]))
    lines = ["(version 1)", "(allow default)", "(deny network*)", "(deny file-write*)",
             paths("allow file-write*", writable),
             '(allow file-write* (literal "/dev/null") (literal "/dev/tty") (regex #"^/dev/fd/") (literal "/dev/dtracehelper"))',
             paths("deny file-write*", fixed)]
    host_only = scope.read_only()
    if host_only:
        lines.append(paths("deny file-write*", host_only))
    lines.append("(deny file-write-unlink " + " ".join("(literal " + grants._sb(p) + ")" for p in keep) + ")")
    back = [str(studio), str(koma_home), str(tmp_dir)] + [str(d) for d in tool_dirs]
    library = os.path.join(home, "Library")
    lines.append(paths("deny file-read-data file-read-xattr", [home]))
    lines.append(paths("allow file-read-data file-read-xattr",
                       back + [os.path.join(library, "Preferences"), os.path.join(library, "Caches")]))
    if closed:
        lines.append(paths("deny file-read-data file-read-xattr", closed))
    lines.append(paths("allow file-read-data file-read-xattr", [str(p) for p in own] + back + [str(r) for r in scope.roots]))
    if hidden:
        lines.append(paths("deny file-read-data file-read-xattr", hidden))
    return "\n".join(lines) + "\n"


def server(agent_dir, *, vault, scope, closed=(), own=(), hidden=()):
    """Write the seat's profile and return its MCP server as {"command", "args", "env"}. ValueError when Koma can't be
    confined or found."""
    if scope is None or not scope.roots:
        raise ValueError("Koma's tools need a folder the worker may write")
    studio = studio_dir(vault)
    entry = studio / "bin" / "koma.ts"
    if not entry.is_file():
        raise ValueError("Koma's tools are not in this vault (Projects/Koma/studio/bin/koma.ts is missing)")
    if not os.path.exists(SANDBOX_EXEC):
        raise ValueError("Koma's tools need macOS's sandbox-exec to confine them, and it is missing")
    user_home = os.path.expanduser("~")
    path = os.pathsep.join(list(dict.fromkeys(SYSTEM_PATH + tuple(os.environ.get("PATH", "").split(os.pathsep)))))
    node = shutil.which("node", path=path)
    if node is None:
        raise ValueError("Koma's tools need node, and it was not found")
    agent_dir = Path(agent_dir)
    tmp = os.path.realpath(grants.own_folder(agent_dir / "koma-tmp"))
    tools = _tool_dirs(path)
    sandbox = agent_dir / "koma.sb"
    old = os.umask(0o077)
    try:
        sandbox.write_text(profile(scope, studio=os.path.realpath(studio), tmp_dir=tmp, home=os.path.realpath(user_home),
                                   koma_home=home_dir(), tool_dirs=tools, closed=closed, own=own, hidden=hidden),
                           encoding="utf-8")
    finally:
        os.umask(old)
    env = {"HOME": user_home, "PATH": os.pathsep.join(list(dict.fromkeys(tools + list(SYSTEM_PATH)))),
           "KOMA_HOME": home_dir(), "TMPDIR": tmp}
    return {"command": SANDBOX_EXEC, "args": ["-f", str(sandbox), node, str(entry), "mcp"], "env": env}


def toml_table(env):
    """An inline TOML table for a Codex ``-c`` override."""
    return "{" + ", ".join(json.dumps(k) + "=" + json.dumps(v) for k, v in env.items()) + "}"
