"""Checks what TAKAMA needs on this Mac, without starting or installing anything.

    python3 doctor.py [--json]

A "needed" line that is missing stops a real studio from starting; an "optional" one switches a feature off.
"""
from __future__ import annotations

import functools
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

from core import runtime_binaries
from core import vault_home
from core.bus import port_free
from work import capture

NATS_DEFAULT = Path.home() / "Library/Application Support/TAKAMA/nats/bin/nats-server"
CHROME = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
          "/Applications/Chromium.app/Contents/MacOS/Chromium",
          "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")


WRITTEN_FOR = {"codex": (0, 177)}  # the version whose features this code relies on, where one is known


@functools.lru_cache(maxsize=None)
def program_version(path):
    """A command's own version line, or None. Never a model call."""
    try:
        done = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return None
    lines = done.stdout.strip().splitlines()
    return lines[0].strip()[:60] if done.returncode == 0 and lines else None


def too_old(brand, version):
    """What to say when a brand's version is older than the one TAKAMA needs, or ""."""
    wanted, found = WRITTEN_FOR.get(brand), re.search(r"(\d+)\.(\d+)", version or "")
    if not wanted or not found or tuple(map(int, found.groups())) >= wanted:
        return ""
    return "older than " + ".".join(map(str, wanted)) + ", which TAKAMA needs: update it before you start"


def nats_server(environment=None, which=shutil.which):
    """The message server's path: the named one, TAKAMA's own, the PATH's or a usual place. None when missing."""
    environment = os.environ if environment is None else environment
    for candidate in (environment.get("TAKAMA_NATS_BIN"), NATS_DEFAULT, which("nats-server"),
                      "/opt/homebrew/bin/nats-server", "/usr/local/bin/nats-server"):
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def _item(name, need, found, detail, fix=""):
    return {"name": name, "need": need, "ok": bool(found), "detail": detail if found else "not found", "fix": "" if found else fix}


def check(*, environment=None, which=shutil.which, module=importlib.util.find_spec, home=None, ports=(),
          system=platform.system, version=sys.version_info, program=program_version):
    """What TAKAMA needs, one {name, need, ok, detail, fix} each, and for a brand its {version, note}. Tests pass their own ways to look."""
    environment = os.environ if environment is None else environment
    items = [
        _item("macOS", "needed", system() == "Darwin", ("macOS " + platform.mac_ver()[0]).strip(),
              "TAKAMA closes folders to agents with the Mac's own sandbox. Other systems can run the demo only."),
        _item("Python 3.9 or later", "needed", tuple(version[:2]) >= (3, 9), "Python %d.%d" % tuple(version[:2]),
              "Install a newer Python 3."),
        _item("sandbox-exec", "needed", Path("/usr/bin/sandbox-exec").is_file(), "/usr/bin/sandbox-exec",
              "It ships with macOS. Without it agents cannot be kept out of private folders."),
    ]
    items.append(_item("nats-py (Python package)", "needed", module("nats"), "importable",
                       "python3 -m pip install nats-py   (start.py --setup offers to do it in its own environment)"))
    server = nats_server(environment, which)
    items.append(_item("nats-server", "needed", server, server or "",
                       "brew install nats-server   (or set TAKAMA_NATS_BIN to the program)"))
    for brand, need, fix in (("claude", "needed", "npm install -g @anthropic-ai/claude-code   then sign in once with: claude"),
                             ("codex", "needed", "npm install -g @openai/codex   then sign in once with: codex"),
                             ("gemini", "optional", "Gemini's agy command; without it the Gemini brand is not offered")):
        try:
            path = runtime_binaries.resolve(brand, which=which, environment=environment)
        except Exception:
            path = None
        version_line = program(str(path)) if path else None
        items.append({**_item(brand + " command line", need, path, str(path or ""), fix),
                      "version": version_line or "", "note": too_old(brand, version_line)})
    ffmpeg, node = which("ffmpeg"), which("node")
    chrome = capture.find_chrome(home) or next((c for c in CHROME if Path(c).is_file()), None)
    items += [
        _item("Chrome, Chromium or Edge", "optional", chrome, chrome or "", "Agents cannot take a screenshot of a page they made."),
        _item("PyMuPDF (Python package)", "optional", module("fitz") or module("pymupdf"), "importable",
              "Replacing text in a PDF is switched off."),
        _item("ffmpeg", "optional", ffmpeg, str(ffmpeg or ""), "Video previews and the demo's video take are left out."),
        _item("node", "optional", node, str(node or ""), "Only for running the page tests and browser checks."),
    ]
    home = Path(home) if home else vault_home.find(environment=environment)
    rules = [n for n in ("AGENTS.md", "SECURITY.md") if not (home / n).is_file()]
    items.append(_item("home folder with its rule files", "needed", home.is_dir() and not rules, str(home),
                       "Missing in " + str(home) + ": " + (", ".join(rules) or "the folder itself") + ". Run: python3 start.py --setup"))
    for port in ports:
        items.append(_item("port " + str(port), "needed", port_free(port), "free",
                           "Something is listening there. Close the other TAKAMA, or set another port."))
    return items


def ready(items):
    return all(i["ok"] for i in items if i["need"] == "needed")


def short(text):
    """The text with the user folder as ``~``: a list pasted into a public report then does not name the Mac's user."""
    return re.sub(re.escape(str(Path.home())) + r"(?![\w.-])", "~", text)


def table(items):
    """The list as people read it, one line for each item."""
    lines = []
    for i in items:
        mark = "ok     " if i["ok"] else ("MISSING" if i["need"] == "needed" else "absent ")
        shown = "  ".join(filter(None, (i["detail"], i.get("version")))) if i["ok"] else "(" + i["need"] + ") " + i["fix"]
        lines.append("  %s  %-32s %s" % (mark, i["name"], shown))
        if i.get("note"):
            lines.append(" " * 11 + i["name"] + " is " + i["note"] + ".")
    lines.append("")
    lines.append("Ready for a real studio." if ready(items) else "Not ready for a real studio yet. The demo runs anyway: python3 start.py --demo")
    return short("\n".join(lines))


if __name__ == "__main__":
    found = check()
    print(json.dumps(found, indent=2) if "--json" in sys.argv else table(found))
    sys.exit(0 if ready(found) else 1)
