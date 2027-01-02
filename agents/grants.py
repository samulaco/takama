"""Turns what an agent may read and write into launch flags and sandbox profiles, one kind per provider.

Codex: a permission profile. Claude: ``--restricted`` plus ``scope_hook.py`` on every edit. Gemini: a macOS Seatbelt
profile. Hermes: no tools, so nothing here, or a Seatbelt profile when it runs Hotaru. ``core/write_scope.py`` decides what
is writable.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

from core.paths import ROOT

# Raise it when what an agent may read or write changes: agents launched under a lower number are rebuilt or held.
POLICY = 13


# -- an agent's own folders ------------------------------------------------------------------------

def own_folder(path):
    """Create ``path`` as a plain folder. Refuses one an agent replaced with a link: starting would open its target."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise ValueError("an agent's own folder was replaced (" + path.name + " is no longer a plain folder); "
                         "Robin must look at " + str(path) + " before it starts again")
    path.mkdir(exist_ok=True)
    return str(path)


def work_dir(state_root, agent_id):
    """The agent's empty working folder, outside the vault."""
    return own_folder(Path(state_root) / "work" / agent_id)


def _roots(scope):
    return [str(root) for root in scope.roots] if scope is not None else []


CODEX_PROFILE = "takama"


def private_roots(state_root):
    """TAKAMA's state folder, or the TAKAMA folder that holds it: no agent may read it."""
    state = Path(os.path.realpath(state_root))
    return [str(state.parent)] if state.parent.name == "TAKAMA" else [str(state)]


# -- Codex -----------------------------------------------------------------------------------------


def codex_flags(scope, *, closed=(), own=(), work=None, hidden=()):
    """Flags for ``codex exec`` and ``codex exec resume``. ``scope`` None is a read-only agent.

    A later entry wins, so the order is fixed: ``closed`` folders are denied, ``own`` reopened to read, ``work`` and the
    writable roots to write, conversation files back to read, and ``hidden`` paths denied last."""
    entries = {str(p): "deny" for p in closed}
    entries.update({str(p): "read" for p in own})
    if work is not None:
        entries[str(work)] = "read" if scope is None else "write"
    entries.update({root: "write" for root in _roots(scope)})
    if scope is not None:
        entries.update({str(p): "read" for p in scope.read_only()})
    entries.update({str(p): "deny" for p in hidden})
    parent = ":read-only" if scope is None else ":workspace"
    table = ("{extends=" + json.dumps(parent) + ", filesystem={"
             + ", ".join(json.dumps(path) + "=" + json.dumps(access) for path, access in entries.items()) + "}}")
    return ["--skip-git-repo-check", "-c", "default_permissions=" + json.dumps(CODEX_PROFILE),
            "-c", "permissions." + CODEX_PROFILE + "=" + table]


# What can open a web page. A project agent asks the helper in research.py instead.
CLAUDE_WEB = ("WebSearch", "WebFetch", "Bash(curl:*)", "Bash(wget:*)")
CLAUDE_BROWSERS = "^mcp__(?!takama__|koma__).*$"      # tool servers Claude adds by itself
CODEX_WEB = ("browser_use", "browser_use_external", "in_app_browser", "computer_use")


def codex_offline(config="~/.codex/config.toml"):
    """Codex settings that close the web, the browser, computer control, apps, plugins and the owner's tool servers.

    Those run outside the sandbox. Reads nothing but server names from the owner's settings."""
    out = ["-c", 'web_search="disabled"']
    for feature in ("apps", "plugins") + CODEX_WEB:
        out += ["-c", "features." + feature + "=false"]
    try:
        text = Path(os.path.expanduser(config)).read_text(encoding="utf-8")
    except OSError:
        text = ""
    for name in sorted(set(re.findall(r'^\s*\[mcp_servers\.("[^"]+"|[A-Za-z0-9_-]+)', text, re.M)) - {"takama"}):
        out += ["-c", "mcp_servers." + name + ".enabled=false"]
    return out


HOME_TOOLS = ("node", "ffmpeg", "ffprobe")
CODEX_PACKAGES = "/node_modules/@openai"   # npm's Codex is a script beside the program it starts
CODEX_SKILLS = ".codex/skills/.system"   # the instructions that ship with Codex, nothing of the owner's


def codex_indoors(home, tmp, codex=None, *, which=shutil.which):
    """(closed, own, flags) that keep a Codex seat out of the owner's user folder and the shared temp folders.

    ``own`` reopens the programs it runs, ``codex`` included, when they are installed there. ``tmp``: its temp folder.
    git stops when it may not read the owner's settings, so it is told to use none."""
    home = os.path.realpath(home)
    own = [p for found in (codex, *map(which, HOME_TOOLS)) if found for p in _way_to(found) if _within(p, home)]
    own += [p[:p.index(CODEX_PACKAGES) + len(CODEX_PACKAGES)] for p in own if CODEX_PACKAGES + "/" in p]
    shared = dict.fromkeys(["/private/tmp", os.path.realpath(tempfile.gettempdir())])
    values = {**dict.fromkeys(("TMPDIR", "TMP", "TEMP"), str(tmp)), "GIT_CONFIG_GLOBAL": "/dev/null"}
    names = "{" + ", ".join(k + "=" + json.dumps(v) for k, v in values.items()) + "}"
    return [home, *shared], list(dict.fromkeys(own)), ["-c", "shell_environment_policy.set=" + names]


def codex_skills(home):
    """The folder of Codex's bundled skills as a list, empty when there is none or it is a link."""
    folder = Path(os.path.realpath(home)) / CODEX_SKILLS
    return [str(folder)] if folder.is_dir() and os.path.realpath(folder) == str(folder) else []


def _way_to(program):
    """The program's real file and the folder of every link on the way to it; each must be readable to follow it."""
    folders, path, left = [], Path("/"), list(Path(os.path.abspath(program)).parts[1:])
    while left and len(folders) < 40:
        step = path / left.pop(0)
        if step.is_symlink():
            folders.append(str(path))
            step = Path(os.path.normpath(path / os.readlink(step)))
            path, left = Path("/"), list(step.parts[1:]) + left
        else:
            path = step
    return folders + [str(path)]


def _within(path, folder):
    return str(path).startswith(str(folder).rstrip("/") + "/")


def _overlaps(folder, roots):
    folder = Path(folder)
    return any(folder == root or folder in root.parents or root in folder.parents for root in map(Path, roots))


# -- Claude ----------------------------------------------------------------------------------------

def only_tools(names, server="takama"):
    """Claude flags and a hook that leave a seat ``names`` and one tool server, and refuse any other tool."""
    others = "^(?!(?:" + "|".join(names) + "|mcp__" + server + "__.*)$)"
    return ["--tools", ",".join(names)], refuse(others)


def refuse(matcher):
    """A hook that refuses every tool whose name matches."""
    return {"matcher": matcher, "hooks": [{"type": "command", "command": "echo 'This tool is not one of yours.' >&2; exit 2"}]}


def claude_flags(scope, scope_file, *, python=sys.executable, readable=(), settings=None, deny_read=(), locked=()):
    """Flags for a Claude agent. ``scope`` None is a read-only agent; ``settings`` are merged with the edit hook.

    ``readable``: folders it may open. ``deny_read``: private paths, closed in every mode. ``locked``: folders that stay
    read-only even without the hook. ``scope_file``: the grant, as the hook reads it."""
    merged = json.loads(json.dumps(settings or {}))
    if deny_read:
        rules = merged.setdefault("permissions", {}).setdefault("deny", [])
        for path in deny_read:
            # "//" marks an absolute path; a path that does not exist yet gets both forms
            if Path(path).is_dir() or not Path(path).exists():
                rules.append("Read(/" + str(path) + "/**)")
            if not Path(path).is_dir():
                rules.append("Read(/" + str(path) + ")")
    merged.setdefault("includeGitInstructions", False)   # git status names private files
    mode = "dontAsk"
    if scope is not None:
        if locked:
            rules = merged.setdefault("permissions", {}).setdefault("deny", [])
            rules += ["Edit(/" + str(folder) + "/**)" for folder in locked if not _overlaps(folder, scope.roots)]
        mode = "acceptEdits"
        hook = {"type": "command",
                "command": " ".join(_quote(p) for p in (python, str(ROOT / "scope_hook.py"), scope_file))
                + " || exit 2"}   # only 2 refuses an edit
        merged.setdefault("hooks", {}).setdefault("PreToolUse", []).append(
            {"matcher": "Edit|Write|MultiEdit|NotebookEdit", "hooks": [hook]})
    flags = ["--restricted", "--permission-mode", mode]
    if merged:
        flags += ["--settings", json.dumps(merged)]
    for root in list(dict.fromkeys(_roots(scope) + [str(r) for r in readable])):
        flags += ["--add-dir", root]
    return flags


# -- Gemini ----------------------------------------------------------------------------------------

def _sb(path):
    """A path as a Seatbelt string. Refuses what cannot be quoted safely."""
    path = str(path)
    if any(c in path for c in '"\\\n\r\0'):
        raise ValueError("path cannot be placed in a sandbox profile: " + repr(path))
    return '"' + path + '"'


def agy_seatbelt(scope, *, work_dir, tmp_dir, gemini_home, home, closed=(), own=(), hidden=(), state=(), mine=()):
    """The Seatbelt profile around one Gemini (agy) seat and the hooks it starts.

    Writes: the grant's roots, its temp folder and agy's own state; never its work folder or agy's settings and plugins.
    Reads: the home folder is closed except agy's state and ``own``. Then, in this order because a later line wins:
    ``closed`` folders shut, the seat's folders reopened, ``state`` shut, ``mine`` reopened, ``hidden`` shut last.
    The writable roots and the folders above each conversation cannot be renamed: rules follow paths."""
    gem = str(Path(gemini_home))
    library = Path(home) / "Library"
    writable = _roots(scope) + [str(tmp_dir), gem + "/antigravity-cli", gem + "/antigravity", gem + "/config/projects",
                                "/private/var/folders", str(library / "Caches")]
    control = "^" + _regex_escape(gem) + "/(.*/)?(settings|mcp_config|config)\\.json$"
    lines = ["(version 1)", "(allow default)", "(deny file-write*)",
             "(allow file-write* " + " ".join("(subpath " + _sb(p) + ")" for p in writable) + ")",
             ] + (["(deny file-write* " + " ".join("(subpath " + _sb(p) + ")" for p in scope.read_only()) + ")"]
                  if scope is not None and scope.read_only() else []) + [
             "(deny file-write-unlink " + " ".join("(literal " + _sb(p) + ")" for p in
                                                   list(dict.fromkeys((scope.keep_folders() if scope is not None else [])
                                                                      + [str(work_dir), str(tmp_dir)]))) + ")",
             '(allow file-write* (literal "/dev/null") (literal "/dev/tty") (regex #"^/dev/ttys[0-9]+$") (regex #"^/dev/fd/") (literal "/dev/dtracehelper"))',
             "(deny file-write* " + " ".join("(subpath " + _sb(p) + ")" for p in [str(work_dir)] + [str(x) for x in state]) + ")",
             "(allow file-write* (subpath " + _sb(tmp_dir) + "))",
             "(deny file-write* " + " ".join("(subpath " + _sb(gem + sub) + ")" for sub in
                                             ("/antigravity-cli/bin", "/antigravity-cli/builtin", "/antigravity-cli/plugins",
                                              "/antigravity/bin", "/antigravity/builtin", "/config/plugins")) + ")",
             '(deny file-write* (regex #"' + control + '"))',
             '(deny process-exec (literal "/usr/bin/open"))',
             "(deny file-read-data file-read-xattr (subpath " + _sb(home) + "))",
             "(allow file-read-data file-read-xattr " + " ".join("(subpath " + _sb(p) + ")" for p in
                                                                 [gem, str(library / "Caches"), str(library / "Preferences"),
                                                                  str(library / "Keychains"), str(work_dir), str(tmp_dir)]
                                                                 + [str(p) for p in own]) + ")"]
    if closed:
        lines.append("(deny file-read-data file-read-xattr " + " ".join("(subpath " + _sb(p) + ")" for p in closed) + ")")
        reopened = [str(p) for p in own] + [str(work_dir), str(tmp_dir)]
        # an allow must name the operations it reopens: a wildcard does not override a named deny
        lines.append("(allow file-read-data file-read-xattr " + " ".join("(subpath " + _sb(p) + ")" for p in reopened) + ")")
    if state:
        lines.append("(deny file-read-data file-read-xattr " + " ".join("(subpath " + _sb(p) + ")" for p in state) + ")")
        back = [str(p) for p in mine] + [str(work_dir), str(tmp_dir)]
        lines.append("(allow file-read-data file-read-xattr " + " ".join("(subpath " + _sb(p) + ")" for p in back) + ")")
    if hidden:
        lines.append("(deny file-read-data file-read-xattr " + " ".join("(subpath " + _sb(p) + ")" for p in hidden) + ")")
    return "\n".join(lines) + "\n"


# -- Hermes in a box -------------------------------------------------------------------------------

def hermes_seatbelt(*, home, programs, reads, writes, lists=(), kept=(), ports=(), online=False):
    """The Seatbelt profile around Hotaru's Hermes, its gateway and his tool server.

    Everything of the owner's is closed: the home folder, other disks and the shared temp folders. Then ``programs`` and
    ``reads`` reopen to read, ``lists`` to see their names, ``writes`` to read and write, and ``kept`` paths inside them are
    shut last. The network is this Mac only, without the local ``ports``; the paid service is reached through ``takama_forward.py``
    outside the box. ``online`` opens the internet, for the box that installs Hermes's packages and holds nothing else."""
    every = lambda paths: " ".join("(subpath " + _sb(p) + ")" for p in paths)
    shut = [str(home), "/Users", "/Volumes", "/private/tmp", "/private/var/folders"]
    lines = ["(version 1)", "(allow default)"]
    if not online:
        lines += ["(deny network-outbound)", '(allow network-outbound (remote ip "localhost:*") ' + every(writes) + ")"]
    if ports:
        lines.append("(deny network-outbound " + " ".join('(remote ip "localhost:' + str(int(p)) + '")' for p in ports) + ")")
    lines += ['(deny process-exec (literal "/usr/bin/open") (literal "/usr/bin/osascript") (literal "/usr/bin/security"))',
              '(deny mach-lookup (global-name "com.apple.pasteboard.1") (global-name "com.apple.SecurityServer"))',
              "(deny appleevent-send)",
              "(deny file-read* " + every(shut) + ")", "(allow file-read-metadata " + every(shut) + ")",
              "(allow file-read* " + " ".join([every([*programs, *reads, *writes])] + ["(literal " + _sb(p) + ")" for p in lists]) + ")",
              "(deny file-write*)",
              "(allow file-write* " + every(writes) + ' (literal "/dev/null") (literal "/dev/tty") (literal "/dev/dtracehelper"))',
              "(deny file-write-unlink " + " ".join("(literal " + _sb(p) + ")" for p in writes) + ")"]
    if kept:
        lines.append("(deny file-read* file-write* " + every(kept) + ")")
    return "\n".join(lines) + "\n"


def _regex_escape(text):
    return "".join("\\" + c if c in ".^$*+?()[]{}|\\" else c for c in text)


# -- the edit hook's file --------------------------------------------------------------------------

def write_scope_file(path, scope):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(scope.describe()), encoding="utf-8")
    return str(path)


def _quote(part):
    part = str(part)
    return "'" + part.replace("'", "'\\''") + "'" if any(c in part for c in " '\"$`\\") else part
