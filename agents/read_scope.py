"""What an agent may read in the vault, from the lists in ``privacy.json``.

``private`` paths are closed to every agent. Main reads the rest; a project agent reads its project and the ``shared``
folders. The root ``rules`` files reach each agent as copies. ``agents/grants.py`` turns this into sandboxes.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from core import owner_settings
from core import write_scope

DATA = owner_settings.find("privacy.json")   # the owner's own file, or the default


def load(path=DATA):
    """(private, shared, rules), as vault-relative paths."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [str(p) for p in data["private"]], [str(p) for p in data["shared"]], [str(p) for p in data["rules"]]


def mark(path=None):
    """A digest of the lists, so the host can tell that the owner changed them since agents were last built."""
    data = json.loads(Path(path or DATA).read_text(encoding="utf-8"))
    lists = {k: v for k, v in data.items() if not k.startswith("_")}
    return hashlib.sha256(json.dumps(lists, sort_keys=True).encode("utf-8")).hexdigest()


def _fold(path):
    return os.path.normpath(str(path)).casefold()


def _inside(path, root):
    path, root = _fold(path), _fold(root)
    return path == root or path.startswith(root.rstrip("/") + "/")


def _linked(vault, folder):
    """Whether ``folder`` passes through a link below ``vault``. A folder outside the vault is never read anyway."""
    real = Path(os.path.realpath(vault))
    folder = Path(os.path.abspath(folder))
    for root in (Path(os.path.abspath(vault)), real):
        try:
            rel = folder.relative_to(root)
        except ValueError:
            continue
        current = real
        for part in rel.parts:
            current = current / part
            if current.is_symlink():
                return True
        return False
    return False


def _carve(root, private_dirs):
    """The largest folders under ``root`` that hold no private folder. Private files in them are denied separately."""
    if root.is_symlink() or not root.is_dir() or any(_inside(root, p) for p in private_dirs):
        return []
    if not any(_inside(p, root) for p in private_dirs):
        return [root]
    out = []
    for child in sorted(root.iterdir()):
        if child.is_dir() and not child.is_symlink():
            out += _carve(child, private_dirs)
    return out


# -- the rules copy --------------------------------------------------------------------------------

def _worker_rules(data):
    """A worker's copy of AGENTS.md: the sections it works from, or the whole file when its headings differ."""
    text = data.decode("utf-8")
    headings = list(re.finditer(r"^#{2,3} .+$", text, flags=re.M))
    wanted = {"## Concurrent Work", "## Folder Map", "### Lead-briefed subtasks (Stage 2)"}
    sections = {}
    for index, heading in enumerate(headings):
        if heading[0] in wanted:
            end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
            sections[heading[0]] = text[heading.start():end].strip()
    if set(sections) != wanted:
        return data
    stage_two = "### Lead-briefed subtasks (Stage 2)"
    body, checklist, _ = sections[stage_two].partition("**Lead brief checklist**")
    if checklist:
        sections[stage_two] = (body.rstrip() + "\n\nThe lead records the approval timestamp and reviewed commit "
                               "hash or SHA-256, names SECURITY.md in the worker read list, claims write paths "
                               "before delegation, and checks `git log -- <path>` for work the brief calls unbuilt.")
    return ("# AGENTS.md for workers\n\n" + "\n\n".join(sections.values()) + "\n").encode("utf-8")


def _lead_rules(data):
    """Main's and a PM's copy of AGENTS.md: the sections a lead works from, or the whole file when its headings differ."""
    text = data.decode("utf-8")
    headings = list(re.finditer(r"^#{2,3} .+$", text, flags=re.M))
    wanted = ["## Concurrent Work", "## Folder Map", "### Lead-briefed subtasks (Stage 2)",
              "## Presenting information to Robin"]
    sections = {}
    for index, heading in enumerate(headings):
        if heading[0] in wanted:
            end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
            sections[heading[0]] = text[heading.start():end].strip()
    if set(sections) != set(wanted):
        return data
    return ("# AGENTS.md for leads (Main and PMs)\n\nSelected sections only; SECURITY.md beside this file is "
            "complete.\n\n" + "\n\n".join(sections[w] for w in wanted) + "\n").encode("utf-8")


# -- one agent's sight -----------------------------------------------------------------------------

class Sight:
    """What one agent may read.

    ``folders``: real folders it may open. ``private``: paths closed to it, existing or not.
    ``rules``: files copied to it at launch. ``whole``: Main's sight, the vault apart from ``private``."""

    def __init__(self, vault, folders, private, rules, whole):
        self.vault, self.folders, self.private, self.rules, self.whole = vault, folders, private, rules, whole

    def describe(self):
        """What it may read, in the words of its launch brief."""
        if self.whole:
            return "the vault apart from Robin's private folders"
        names = [os.path.relpath(f, self.vault) for f in self.folders]
        return "only " + ", ".join(names) if names else "nothing in the vault"

    def opens(self, path):
        """Whether ``path`` is in a folder it may open and in no private one."""
        return any(_inside(path, f) for f in self.folders) and not any(_inside(path, p) for p in self.private)

    def copy_rules(self, into, *, worker=False, lead=False):
        """Copy the rule files into ``into``/rules and return that folder. Follows no link an agent left there."""
        target = Path(into) / "rules"
        if target.is_symlink() or (target.exists() and not target.is_dir()):
            target.unlink()
        target.mkdir(parents=True, exist_ok=True)
        for rule in self.rules:
            data = Path(rule).read_bytes()
            if worker and rule.name == "AGENTS.md":
                data = _worker_rules(data)
            elif lead and rule.name == "AGENTS.md":
                data = _lead_rules(data)
            write_scope.write_fresh(target / rule.name, data)
        return str(target)


def _nested_meta(base, depth=3):
    """The conversation and held-takes folders of projects inside ``base``, ``depth`` levels down, never through links."""
    found = []
    for here, dirs, _files in os.walk(base):
        here_path = Path(here)
        level = len(here_path.relative_to(base).parts)
        dirs[:] = [d for d in dirs if not d.startswith(".") and not (here_path / d).is_symlink()]
        if level >= depth:
            dirs[:] = []
        for d in dirs:
            if d.casefold() == "takama" and here_path != base:
                found += [here_path / d / "threads", here_path / d / "held"]
    return found


def for_agent(vault, role, folder=None, *, data=None, unseen=(), also=(), alone=False):
    """The Sight of an agent with this role in the project ``folder``.

    ``unseen``: folders in the project closed to it too, such as other makers' takes. ``also``: folders a resident may
    read besides its own. ``alone``: its project is all it reads, without shared folders or rule files. Conversations and
    held takes stay closed in all of them: agents read those through TAKAMA."""
    private_rel, shared_rel, rules_rel = data if data is not None else load()
    given, vault = vault, Path(os.path.realpath(vault))
    private = [vault / p for p in private_rel]
    rules = [vault / p for p in rules_rel if (vault / p).is_file()] if not alone else []
    private_dirs = [p for p in private if p.is_dir()]
    if role == "main":
        bases, whole = [vault], True
    else:
        bases = [Path(os.path.realpath(folder))] if folder and not _linked(given, folder) else []
        bases += [vault / p for p in shared_rel if (vault / p).is_dir()] if not alone else []
        for extra in also:
            if _linked(given, extra) or not Path(extra).is_dir():
                continue
            extra = Path(os.path.realpath(extra))
            bases.append(extra)
            private = private + [extra / "TAKAMA" / "threads", extra / "TAKAMA" / "held"] + _nested_meta(extra)
        whole = False
        if bases and folder:
            private = private + [bases[0] / "TAKAMA" / "threads"]
            private = private + [bases[0] / "TAKAMA" / "held"]
            private = private + _nested_meta(bases[0])
            for rel in unseen or ():
                path = vault / os.path.normpath(str(rel).strip("/"))
                if _inside(path, bases[0]) and _fold(path) != _fold(bases[0]) and path not in private:
                    private = private + [path]
    folders = []
    for base in bases:
        if not _inside(base, vault):
            continue
        folders += [f for f in _carve(base, private_dirs) if f not in folders]
    return Sight(vault, folders, private, rules, whole)
