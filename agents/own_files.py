"""File tools for an agent whose own program has none: list, read, write, edit and search in its one folder.

They run in the agent's tool server (``takama_mcp.py``), inside its sandbox. Paths are written from the vault's top folder, as
everywhere in TAKAMA. No link is followed, and hidden files and TAKAMA's conversation files stay closed.
"""
from __future__ import annotations

import os
from pathlib import Path

LINES, CHARACTERS = 1500, 40_000  # shown of a file at once
LISTED, MATCHES = 400, 80
WRITTEN = 2_000_000  # characters of one file
CLOSED = ("takama/threads", "takama/held")

_TEXT = {"type": "string"}
_WHOLE = {"type": "integer", "minimum": 1}


def _tool(name, description, required, **properties):
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "additionalProperties": False, "required": list(required), "properties": properties}}


TOOLS = [
    _tool("list_files", "List what is in your folder, or in a folder inside it: each file's path and size.", (), folder=_TEXT),
    _tool("read_file", "Read a text file of yours, with line numbers. from_line continues a long one. For pictures, film and "
          "pages use preview_media or screenshot.", ("path",), path=_TEXT, from_line=_WHOLE),
    _tool("write_file", "Write a whole file in your folder: a page, a drawing (svg), a text. Folders on the way are made. It replaces "
          "a file that is there.", ("path", "text"), path=_TEXT, text=_TEXT),
    _tool("edit_file", "Change part of a file of yours: old is the exact text now there, once, and new takes its place.",
          ("path", "old", "new"), path=_TEXT, old=_TEXT, new=_TEXT),
    _tool("search_files", "Find words in your text files: each match with its file and line.", ("words",), words=_TEXT, folder=_TEXT)]
NAMES = tuple(tool["name"] for tool in TOOLS)
STEPS = {"list_files": "Glob", "read_file": "Read", "write_file": "Write", "edit_file": "Edit", "search_files": "Grep"}  # as Claude names them


class Refused(Exception):
    """Why a call was not done, in one sentence for the agent."""


class Files:
    def __init__(self, root, name):
        self.root, self.name = Path(os.path.realpath(root)), name.strip("/")

    def path(self, given):
        """The real path of ``Projects/Me/a.md`` or ``a.md``. Refuses one that leads out of the folder."""
        if not isinstance(given, str) or not given.strip() or len(given) > 1000 or "\0" in given:
            raise Refused("Say which file, for example " + self.name + "/notes.md")
        text = os.path.normpath(given.strip())
        inside = text[len(self.name):].strip("/") if text == self.name or text.startswith(self.name + "/") else text
        parts = Path(inside).parts
        if os.path.isabs(inside) or ".." in parts or inside == text and parts[:1] == Path(self.name).parts[:1]:
            raise Refused("You can open files in " + self.name + " only")
        if any(part.startswith(".") for part in parts) or "/".join(parts[:2]).casefold() in CLOSED:
            raise Refused("That one is closed to you")
        full = self.root.joinpath(*parts)
        if Path(os.path.realpath(full)) != full:
            raise Refused("Links are not followed")
        return full

    def real(self, given):
        """The real path of a file he named, for TAKAMA's record of what he opened, or None."""
        try:
            return str(self.path(given))
        except Refused:
            return None

    def said(self, full):
        return "/".join((self.name, *full.relative_to(self.root).parts))

    def _walk(self, folder):
        """Every file in a folder that may be opened, by name."""
        top = self.path(folder) if folder else self.root
        if not top.is_dir():
            raise Refused("There is no folder " + self.said(top))
        for here, dirs, files in os.walk(top):
            at = Path(here)
            open_ = lambda name: not name.startswith(".") and not (at / name).is_symlink()
            dirs[:] = sorted(d for d in dirs if open_(d) and "/".join((at / d).relative_to(self.root).parts).casefold() not in CLOSED)
            yield from (at / name for name in sorted(files) if open_(name))

    def _text(self, full):
        if not full.is_file():
            raise Refused("There is no file " + self.said(full))
        data = full.read_bytes()
        if b"\0" in data[:4000]:
            raise Refused(self.said(full) + " is not text. preview_media shows pictures and film")
        return data.decode("utf-8", "replace")

    # -- the tools ---------------------------------------------------------------------------------

    def list_files(self, folder=None):
        rows = [self.said(f) + " · " + str(f.stat().st_size) + " bytes" for f in self._walk(folder)]
        more = ["and " + str(len(rows) - LISTED) + " more: list a folder inside"] if len(rows) > LISTED else []
        return "\n".join(rows[:LISTED] + more) or "Nothing here yet"

    def read_file(self, path, from_line=1):
        lines = self._text(self.path(path)).splitlines()
        if type(from_line) is not int or from_line < 1:
            raise Refused("from_line is a whole number from 1")
        out, size = [], 0
        for number, line in enumerate(lines[from_line - 1:from_line - 1 + LINES], from_line):
            line = str(number) + "\t" + line
            size += len(line)
            if size > CHARACTERS and out:
                break
            out.append(line[:CHARACTERS])
        end = from_line - 1 + len(out)
        return "\n".join(out + (["(more from line " + str(end + 1) + " of " + str(len(lines)) + ")"] if end < len(lines) else [])) or "(empty)"

    def write_file(self, path, text):
        full = self.path(path)
        if full == self.root or full.is_dir():
            raise Refused("That is a folder. Give the file a name")
        if not isinstance(text, str) or len(text) > WRITTEN:
            raise Refused("text is what the file will hold, up to " + str(WRITTEN) + " characters")
        there = full.exists()
        full.parent.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(full, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644), "w", encoding="utf-8") as out:
            out.write(text)
        return ("Replaced " if there else "Wrote ") + self.said(full) + ", " + str(len(text)) + " characters"

    def edit_file(self, path, old, new):
        full = self.path(path)
        text = self._text(full)
        count = text.count(old) if isinstance(old, str) and old else 0
        if count != 1 or not isinstance(new, str):
            raise Refused("old is in " + self.said(full) + " " + str(count) + " times. It has to be there exactly once")
        self.write_file(path, text.replace(old, new))
        return "Changed " + self.said(full)

    def search_files(self, words, folder=None):
        if not isinstance(words, str) or not words.strip():
            raise Refused("Say which words to look for")
        found = []
        for f in self._walk(folder):
            try:
                lines = self._text(f).splitlines() if f.stat().st_size <= WRITTEN else []
            except (Refused, OSError):
                continue
            for number, line in enumerate(lines, 1):
                if words.casefold() in line.casefold():
                    found.append(self.said(f) + ":" + str(number) + ": " + line.strip()[:200])
                    if len(found) == MATCHES:
                        return "\n".join(found + ["(there may be more)"])
        return "\n".join(found) or "Nothing found"

    def call(self, name, args):
        """Run one tool. The answer is always text: a refusal or a failure says why."""
        try:
            return getattr(self, name)(**args)
        except Refused as exc:
            return "Not done. " + str(exc)
        except TypeError:
            return "Not done. " + name + " takes: " + ", ".join(next(t for t in TOOLS if t["name"] == name)["inputSchema"]["properties"])
        except OSError as exc:
            return "Not done. " + (exc.strerror or type(exc).__name__)
