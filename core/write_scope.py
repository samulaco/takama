"""Where an agent may write: its granted folders without protected documents, private folders and TAKAMA's own files.

Protected documents change through proposals the owner approves, one by one or in a batch. ``agents/grants.py`` turns
the result into sandboxes; ``scope_hook.py`` checks each Claude edit with ``check``, so this file imports only paths.
"""
from __future__ import annotations

import os
from pathlib import Path

from core.paths import ROOT

INDIVIDUAL = ("SECURITY.md", "AGENTS.md", "CLAUDE.md", "Me/SOUL.md", "Decisions")   # proposals approved one by one
BATCHED = ("Me/Me.md", "Knowledge", "Skills", "Templates")                          # proposals approved together
CLOSED = ("Me", "Journal/Daily", "Archive")
# Closed in every folder: version control, credentials, and settings that make another program run code.
NEVER_NAMES = {".git", ".github", ".husky", ".vscode", ".idea", ".obsidian", ".env", ".envrc", ".ssh",
               ".aws", ".codex", ".claude", ".gnupg", ".netrc", ".npmrc", ".pypirc", ".mcp.json"}
HOST = ROOT
MAX_ROOTS = 400


def _inside(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _inside_any_case(path, root):
    """``_inside`` for disks that ignore case, as macOS does."""
    return _inside(Path(str(path).casefold()), Path(str(root).casefold()))


NEVER_FOLDED = {name.casefold() for name in NEVER_NAMES}


def link_in(vault, rel):
    """The first link on the vault-relative path ``rel``, or None. A grant through a link would open another folder."""
    current = Path(os.path.realpath(vault))
    for part in Path(rel).parts:
        current = current / part
        if current.is_symlink():
            return current.relative_to(os.path.realpath(vault)).as_posix()
    return None


def write_fresh(path, data, mode=0o644):
    """Write bytes as a new file in a folder an agent can also write. Replaces a file or link left there, follows none."""
    path = Path(path)
    if path.is_dir() and not path.is_symlink():
        raise ValueError(str(path) + " is a folder where TAKAMA writes a file; Robin must look at it")
    if os.path.lexists(path):
        path.unlink()
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), mode)
    with os.fdopen(handle, "wb") as out:
        out.write(data)


HOST_ONLY = ("threads", "held")  # in a project's TAKAMA/: conversations and takes not yet shown


def _is_threads(parts):
    """Whether the lower-case path ``parts`` lie in a folder only the host writes."""
    return any(parts[i] == "takama" and parts[i + 1] in HOST_ONLY for i in range(len(parts) - 1))


class WriteScope:
    """One agent's writable area: ``roots`` are the largest folders and files under ``bases`` that hold nothing closed."""

    def __init__(self, vault_root, bases, *, host=HOST):
        self.vault = Path(os.path.realpath(vault_root))
        self.host = Path(os.path.realpath(host))
        self.bases = [Path(os.path.realpath(b)) for b in bases]
        for base in self.bases:
            if not _inside(base, self.vault):
                raise ValueError("write scope must stay inside the vault")
        self.roots, self._memo = [], {}
        for base in self.bases:
            self.roots += self._carve(base)
        if len(self.roots) > MAX_ROOTS:
            raise ValueError("write scope too fragmented; narrow the grant")

    # -- finding the writable roots ----------------------------------------------------------------

    def tier(self, path):
        """individual, batched, never, closed, or None when it is not protected. Takes a real path, in any case."""
        path = Path(path)
        if _inside_any_case(path, self.host):
            return "never"
        if not _inside_any_case(path, self.vault):
            return "never"
        rel = Path(str(path).casefold()).relative_to(Path(str(self.vault).casefold()))
        parts = rel.parts
        if any(part in NEVER_FOLDED or part.startswith(".env") for part in parts):
            return "never"
        if _is_threads(parts):
            return "never"
        if parts and parts[0].startswith(".") and parts[0] != ".ds_store":
            return "never"
        text = rel.as_posix()
        for tier, entries in (("individual", INDIVIDUAL), ("batched", BATCHED), ("closed", CLOSED)):
            for entry in entries:
                folded = entry.casefold()
                if text == folded or text.startswith(folded + "/"):
                    return tier
        return None

    def _contains_closed(self, directory):
        if directory in self._memo:
            return self._memo[directory]
        self._memo[directory] = result = self._scan(directory)
        return result

    def _scan(self, directory):
        """Whether ``directory`` holds anything closed, by the rules of ``tier``. Links do not count: sandboxes use real paths."""
        if _inside_any_case(self.host, directory):
            return True
        rel = directory.relative_to(self.vault).as_posix().casefold() if directory != self.vault else ""
        prefix = rel + "/" if rel else ""
        for entry in INDIVIDUAL + BATCHED + CLOSED:
            folded = entry.casefold()
            if folded.startswith(prefix) and folded != rel:
                return True
        try:
            return any(child.name.casefold() in NEVER_FOLDED or child.name.casefold().startswith(".env")
                       or (directory == self.vault and child.name.startswith(".") and child.name.casefold() != ".ds_store")
                       or (child.is_dir() and not child.is_symlink() and self._contains_closed(child))
                       for child in directory.iterdir())
        except OSError:
            return True

    def _carve(self, path):
        if path.is_symlink() or self.tier(path) is not None:
            return []
        if path.is_file():
            return [path]
        if not path.is_dir():
            return []
        if not self._contains_closed(path):
            return [path]
        roots = []
        for child in sorted(path.iterdir()):
            roots += self._carve(child)
        return roots

    # -- checking a path ---------------------------------------------------------------------------

    def resolve(self, path):
        """The real path of a file; for a new one, its folder's real path."""
        path = Path(path)
        if not path.is_absolute():
            raise ValueError("absolute path required")
        if path.exists() or path.is_symlink():
            return Path(os.path.realpath(path))
        return Path(os.path.realpath(path.parent)) / path.name

    def check(self, path):
        """(allowed, reason). Checks the path as written and the real one, so a link cannot hide a closed folder."""
        try:
            real = self.resolve(path)
        except (ValueError, OSError):
            return False, "write path must be an absolute path"
        if _is_threads(Path(os.path.abspath(path)).as_posix().casefold().split("/")):
            return False, "closed to agents: conversation files and held takes are written by TAKAMA only"
        tier = self.tier(real)
        if tier == "individual":
            return False, "protected document: propose the change; Robin approves it individually"
        if tier == "batched":
            return False, "protected document: propose the change for Robin's batched review"
        if tier in ("never", "closed"):
            return False, "closed to agents: " + (real.relative_to(self.vault).as_posix()
                                                  if _inside(real, self.vault) else "outside the vault")
        if not any(real == root or _inside(real, root) for root in self.roots):
            return False, "outside this agent's write scope"
        return True, None

    def read_only(self, depth=4):
        """The host-only folders inside the writable roots, looked for ``depth`` levels down; sandboxes keep them read-only."""
        found = []
        for root in self.roots:
            if not root.is_dir():
                continue
            for dirpath, dirnames, _ in os.walk(root):
                here = Path(dirpath)
                if here.name.casefold() == "takama":
                    found += [here / d for d in dirnames if d.casefold() in HOST_ONLY]
                level = len(here.relative_to(root).parts)
                dirnames[:] = [d for d in dirnames if not d.startswith(".") and d.casefold() not in HOST_ONLY] if level < depth else []
        return found

    def keep_folders(self):
        """Folders it may write in but not rename: the roots and those above a conversation, whose rules follow the path."""
        keep = [Path(root) for root in self.roots if Path(root).is_dir()]
        for folder in self.read_only():
            root = next((r for r in self.roots if _inside(folder, r)), None)
            parent = folder.parent
            while root is not None and parent != root and _inside(parent, root):
                keep.append(parent)
                parent = parent.parent
        return list(dict.fromkeys(keep))

    # -- to and from the edit hook -----------------------------------------------------------------

    def describe(self):
        return {"vault": str(self.vault), "host": str(self.host), "bases": [str(b) for b in self.bases],
                "roots": [str(r) for r in self.roots], "network": False}

    @classmethod
    def from_description(cls, data, *, host=HOST):
        """The scope ``describe`` wrote down."""
        scope = cls.__new__(cls)
        scope.host = Path(os.path.realpath(data.get("host", host)))
        scope.vault = Path(os.path.realpath(data["vault"]))
        scope.bases = [Path(b) for b in data["bases"]]
        scope.roots = [Path(r) for r in data["roots"]]
        return scope


def for_grant(vault_root, paths, *, host=HOST):
    """The WriteScope for a grant's vault-relative paths; "" is the whole vault.

    Refuses a path through a link, before and after resolving it, so a folder swapped in between is caught."""
    vault = Path(os.path.realpath(vault_root))
    for p in paths:
        link = link_in(vault, p) if p else None
        if link is not None:
            raise ValueError("an approved folder passes through a link (" + link + "); Robin must look at it "
                             "before this agent starts")
    scope = WriteScope(vault, [vault / p if p else vault for p in paths], host=host)
    for p, base in zip(paths, scope.bases):
        if base != (vault / p if p else vault):
            raise ValueError("an approved folder changed while it was being checked (" + p + "); Robin must look at it")
    return scope


EDIT_TOOLS = {"Edit": "file_path", "Write": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}


def claude_decision(scope, tool, tool_input):
    """("allow", None) or ("deny", reason) for an edit tool, ("ask", None) for any other tool."""
    field = EDIT_TOOLS.get(tool)
    if field is None:
        return "ask", None
    path = tool_input.get(field) if isinstance(tool_input, dict) else None
    if not isinstance(path, str) or not path:
        return "deny", "edit request has no file path"
    allowed, reason = scope.check(path)
    return ("allow", None) if allowed else ("deny", reason)
