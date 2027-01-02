"""The vault's skills an agent may open, for the ``/`` menu: every folder in ``Skills`` that holds a ``SKILL.md``."""
from __future__ import annotations

import os
import re
from pathlib import Path

from agents import read_scope
from agents import resident_home
from core import kits

FOLDER, FILE = "Skills", "SKILL.md"
HEAD = 4096      # bytes read of each file: its header is at the top
ABOUT_MAX = 200


def _about(text):
    """The ``description`` in the file's header, as one line, or ''."""
    header = re.match(r"---\n(.*?)\n---", text, re.S)
    said = re.search(r"^description:[ \t]*(\S.*)$", header[1], re.M) if header else None
    return " ".join(said[1].strip("\"' ").split())[:ABOUT_MAX] if said and said[1] not in (">", "|", ">-", "|-") else ""


def for_agent(vault, agent, folder):
    """``[{name, path, about}]`` by name. Empty for a brand that opens no files. Links are not followed."""
    if vault is None or str(agent.get("provider")).startswith("hermes"):
        return []
    root = Path(os.path.realpath(vault))
    try:
        names = sorted(p.name for p in (root / FOLDER).iterdir() if not p.name.startswith("."))
    except OSError:
        return []
    sight = read_scope.for_agent(vault, agent["role"], folder, alone=resident_home.alone(agent))
    out = []
    for name in names:
        rel = FOLDER + "/" + name + "/" + FILE
        data = kits.read_regular(root, rel, HEAD) if sight.opens(root / rel) else None
        if data is not None:
            words = name.replace("-", " ").replace("_", " ")
            out.append({"name": words[:1].upper() + words[1:], "path": rel, "about": _about(data.decode("utf-8", "replace"))})
    return out
