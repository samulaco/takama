"""What every part of the studio shares: who is who, limits, fixed words and refusals."""
from __future__ import annotations

import os
import posixpath
import re
from datetime import datetime, timezone

ROBIN = "robin"
# A brand's own words for a sign-in that ran out.
SIGNED_OUT = re.compile(r"log(ged)?[ -]?(in|out)|login expired|/login|signed out|sign in", re.I)
ROLES = ("main", "pm", "worker")
ACTIVITY_CAP = 500
ROOM_KINDS = ("project", "work", "direct")
HOST_SENDER = "takama"  # lines the host writes
MAX_WAKE_MINUTES = 24 * 60
EVERYONE = re.compile(r"(?<![\w@])@(?:everyone|all)\b", re.I)
# The refusal when Main would speak for a project that has a PM.
THROUGH_PM = "{project} has a PM ({pm}), who runs its workers. Write to {pm} instead: a goal, a priority or a question."
HELD_BY_ROBIN = "held by Robin"
HELD_BY_PM = "held by its PM"
USAGE_LIMIT = "usage limit until "  # then the time it lifts
MAX_ATTACHMENTS = 20
# Main's vault-relative folder. A demo or test host names its own.
DESK_FOLDER = os.environ.get("TAKAMA_DESK_FOLDER", "Operations/TAKAMA Desk Aki")


def _token(value):
    """A folder-safe form of an id."""
    return re.sub(r"[^A-Za-z0-9_-]+", "-", str(value)).strip("-") or "x"


def _is_output(path):
    """Whether a reported file can be a take: not a handoff, and not TAKAMA's own file in a project."""
    parts = str(path).split("/")
    return parts[-1].casefold() != "handoff.md" and "TAKAMA" not in parts[:-1]


STANDING = DESK_FOLDER + "/standing.md"  # the owner's standing instructions to Main
SAVE_RULE, SKIP_RULE = "Save it", "Don't save"
# Starts an answer that fits none of the options; its ``choice`` is None.
OWN_WORDS = "In my own words:"
REPORT_READS = "report_reads"  # entry id -> {"at"}: opened, or changes asked for
REPORT_DISMISSED = "report_dismissed"  # entry id -> {"at"}: its "needs" dismissed
NEEDS_MAX = 200


class ToolError(Exception):
    """A tool call was refused; the message is shown to the calling agent."""


class Conflict(ToolError):
    """The owner tried to answer or settle something already settled (HTTP 409)."""


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def unix(iso):
    """The Unix time of an ISO time, or None."""
    try:
        return datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return None


def _within_root(path, root):
    root = posixpath.normpath(str(root))
    return path == root or path.startswith(root.rstrip("/") + "/")


def _resolve_option(options, option):
    """(index, text) of the option the owner chose: by index, by numeric string, or by text only one option has."""
    if isinstance(option, bool):
        raise ToolError("option must be one of the entry's options")
    if isinstance(option, int):
        if 0 <= option < len(options):
            return option, options[option]
        raise ToolError("option index out of range")
    if isinstance(option, str):
        if options.count(option) > 1:
            raise ToolError("several options read the same; answer by number")
        if option in options:
            return options.index(option), option
        try:
            index = int(option)
        except ValueError:
            pass
        else:
            if 0 <= index < len(options):
                return index, options[index]
    raise ToolError("option must be one of the entry's options")


def _clock(seconds):
    minutes, rest = divmod(float(seconds), 60)
    return "%02d:%05.2f" % (minutes, rest)


def _attachment_lines(attachments, about):
    """The plain-text record of what a message points at, appended to its body."""
    def describe(item):
        bits = ["`" + item["path"] + "`"]
        if item.get("region"):
            x, y, w, h = (round(v * 100) for v in item["region"])
            bits.append("region at " + str(x) + "%, " + str(y) + "% (" + str(w) + "% × " + str(h) + "%)")
        if item.get("time") is not None:
            bits.append("at " + _clock(item["time"]))
        if item.get("quote"):
            bits.append("passage “" + item["quote"][:200] + "”")
        return " ".join(bits)
    lines = []
    if about:
        lines.append("About " + describe(about))
    lines += ["Attached: " + describe(item) for item in attachments]
    return "\n\n" + "\n".join(lines)
