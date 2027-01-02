"""Opens a macOS Terminal window for the owner, on an agent's own CLI session or a brand's sign-in, and closes it.

``attach.py`` finds these same commands in the process table, so TAKAMA never wakes a session that is open here.
macOS asks the owner once whether TAKAMA may control Terminal: never suppress or work around that.
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

CLOSER = Path(__file__).resolve().parent.parent / "close_window.js"
_ARG_PATTERN = re.compile(r"^[A-Za-z0-9._:/=@+-]+$")


class TerminalError(Exception):
    """The requested command could not be validated or Terminal could not be opened."""


def applescript_string(text: str) -> str:
    """Escape text for a double-quoted AppleScript string. The backslash goes first, or it is escaped twice."""
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _validate(argv) -> None:
    """Raise unless ``argv`` is a real program and plain arguments."""
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) for a in argv):
        raise TerminalError("argv must be a non-empty list of strings")

    program = argv[0]
    if not os.path.isabs(program):
        raise TerminalError("argv[0] must be an absolute path")
    if not os.path.isfile(program):
        raise TerminalError("argv[0] must be an existing regular file: " + program)
    if not os.access(program, os.X_OK):
        raise TerminalError("argv[0] must be executable: " + program)

    for arg in argv[1:]:
        if not _ARG_PATTERN.match(arg):
            raise TerminalError("argument " + repr(arg) + " contains characters not allowed in a terminal command")


def open_in_terminal(argv, *, close=False, run=subprocess.run) -> str:
    """Open a Terminal window running ``argv``. Returns its command. With ``close``, the window closes when the command
    succeeds; one that failed stays open to be read."""
    _validate(argv)

    display = shlex.join(argv)
    line = display
    if close:
        line += " && " + shlex.join([sys.executable, str(Path(__file__).resolve())]) + ' "$(tty)" && exit'
    escaped = applescript_string(line)
    command = [
        "osascript",
        "-e", 'tell application "Terminal" to activate',
        "-e", 'tell application "Terminal" to do script "' + escaped + '"',
    ]

    try:
        result = run(command, capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        raise TerminalError("osascript timed out opening Terminal") from exc
    except OSError as exc:
        raise TerminalError("osascript could not be started: " + str(exc)) from exc

    if result.returncode != 0:
        message = "osascript exited with code " + str(result.returncode)
        stderr = (result.stderr or "")[-200:]
        if stderr:
            message += ": " + stderr
        raise TerminalError(message)

    return display


def close_when_idle(tty, url="", *, run=subprocess.Popen):
    """Close the Terminal window on ``tty`` once nothing runs in it, and the browser tabs at ``url`` if one is given.
    The helper has its own session, or it would count as running in the window."""
    try:
        run(["/usr/bin/osascript", "-l", "JavaScript", str(CLOSER), url, tty],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return False
    return True


# The launcher and a sign-in window run this file with their own tty
if __name__ == "__main__":
    close_when_idle(sys.argv[1])
