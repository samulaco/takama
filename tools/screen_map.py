#!/usr/bin/env python3
"""Builds SCREENS.md from the page's code: each screen, how it is reached, and where each control's words are.

    python3 tools/screen_map.py [--check]      --check only says whether the index is current

It finds controls by the helpers that make them, by ``<button>``, and by titles, labels and lists of choices.
Words decided while the page runs appear as an ellipsis.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "ui"
INDEX = ROOT / "SCREENS.md"

# Name, how it is reached, what it is, and its files, the one to open first leading.
SCREENS = [
    ("Home and Worlds", "The TAKAMA mark; `?view=worlds`", "Main, floating, with one line that says what waits; and every open "
     "project as a planet.", "space space.html astronaut planets world-ties closing"),
    ("A world", "A planet in Worlds, Overview and files on a project's board, or `?view=world&world=<id>`", "One project from the inside: its files, its overview and what it agreed.",
     "library project-edit room floors overview agreed mood"),
    ("Main Group", "Main Group in the list of conversations, or `?view=group`",
     "One chat with Main and every project lead: their key messages in order, and a line to write to any of them or to everyone.",
     "group group-message group-write group-since"),
    ("Main", "Main in the top bar or in the list of conversations, or `?view=canvas`",
     "Main's conversation, with a panel for what the projects are doing, their files and Main's canvas.", "main-panel shelf"),
    ("Canvas", "A project in the list of conversations, `?view=canvas&world=<id>`, or Canvas beside Main",
     "A project's conversation with its canvas. Main's canvas is the same one, in its panel.",
     "work dock chat slash thread-list earlier here pointing seat pause hermes board board-tools board-selection board-objects board-dated board-edits board-agents board-gestures board-keys board-view objects draw diagram notes-board journal shelf doctools line replay"),
    ("An open file", "A file on the canvas or in a world", "Reading, marking up and editing one file.",
     "files writer marks picture redline notes notes-file notes-list"),
    ("Explore", "`?view=explore&side=commons`, `playground`, `inspiration` or `found`",
     "The Open Studio, Hotaru's moon, Inspiration and Discoveries.",
     "commons hotaru moon moon-rail moon-thoughts moon-notes moon-taste moon-mind moon-talk playground inspiration discover"),
    ("Waiting for you", "The tray button, top right", "Everything that waits for the owner, one at a time.", "waiting"),
    ("Menu and windows", "The menu button, top right", "Brands, budgets, and what can be set for one agent. The menu itself is `settings` in `space.js`.",
     "access budgets agent-settings views panel surface"),
    ("Terminals", "Terminals in the menu", "An agent's real session, in a window, and the notice when one waits for a choice.", "terminals terminal-ask term.html term"),
]
WORDS = re.compile(r"'((?:[^'\\\n]|\\.)*)'|\"((?:[^\"\\\n]|\\.)*)\"|`((?:[^`\\]|\\.)*)`")
CALL = re.compile(r"(?<![\w.$])(btn|action|modal|input|select|button)\(")
CHOICE = re.compile(r"\['[a-z][\w-]*',\s*'([A-Z0-9][^'\n]{1,40})'")  # a key, then the words for it
NAMES = re.compile(r"=\s*\[((?:'[A-Z][\w ]*',\s*){2,}'[A-Z][\w ]*')\]")  # only words, such as the places
SET = re.compile(r"setAttribute\('aria-label',|\.title\s*=(?!=)")
NAMED = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?(?:function\s+(\w+)|(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>)")
KIND = {"btn": "button", "action": "button", "button": "button", "modal": "window", "input": "field", "select": "choice"}


def arguments(text, at):
    """The top-level arguments of the call whose bracket opens just before ``at``."""
    out, depth, start, i = [], 0, at, at
    while i < len(text):
        c = text[i]
        if c in "'\"`":
            found = WORDS.match(text, i)
            i = found.end() if found else i + 1
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                out.append(text[start:i])
                return out
            depth -= 1
        elif c == "," and depth == 0:
            out.append(text[start:i])
            start = i + 1
        i += 1
    return out


def spoken(code):
    """The words an argument can show: ``'Close '+name`` gives "Close …", a choice gives each side.
    Text that is only compared with, or used as a key, is left out."""
    out = []
    code = re.sub(r"[=!]==?\s*(?:'[^']*'|\"[^\"]*\")|\[(?:'[^']*'|\"[^\"]*\")\]", " ", code)
    for found in WORDS.finditer(code):
        words = next(g for g in found.groups() if g is not None)
        words = re.sub(r"\$\{[^}]*\}", "…", words).replace("\\'", "'").replace('\\"', '"')
        before, after = code[:found.start()].rstrip(), code[found.end():].lstrip()
        words = ("…" if before.endswith("+") and not words.startswith("…") else "") + words + ("…" if after.startswith("+") else "")
        if re.search(r"[A-Za-z]{2}", words) and "<" not in words:
            out.append(re.sub(r"\s+", " ", words).strip())
    return out


def inside(lines, row):
    """The nearest named function around a line, found by indentation."""
    depth = len(lines[row]) - len(lines[row].lstrip())
    found = NAMED.match(lines[row])
    if found:
        return found[1] or found[2]
    for line in reversed(lines[:row]):
        if not line.strip():
            continue
        here = len(line) - len(line.lstrip())
        if here < depth:
            depth = here
            found = NAMED.match(line)
            if found:
                return found[1] or found[2]
    return ""


def value(text, at):
    """The code assigned from ``at``, up to the end of the statement or the bracket around it.
    A statement goes on over the lines that are indented more than its first."""
    first = text[text.rfind("\n", 0, at) + 1:at]
    depth, rows = len(first) - len(first.lstrip()), text[at:at + 2000].split("\n")
    kept = [rows[0]]
    for line in rows[1:]:
        if not line.strip() or len(line) - len(line.lstrip()) <= depth:
            break
        kept.append(line.strip())
    given = arguments("".join(kept) + ")", 0)
    return given[0].split(";")[0] if given else ""


def filename(name):
    return name if "." in name else name + ".js"


def controls(name):
    """(words, kind, function) for each control a page file makes, in the order they appear."""
    text = (UI / filename(name)).read_text(encoding="utf-8")
    lines, out = text.split("\n"), []

    def add(words, kind, at):
        row = text.count("\n", 0, at)
        if not lines[row].lstrip().startswith(("//", "*", "/*")):
            out.append((words, kind, inside(lines, row)))

    for found in CALL.finditer(text):
        if text[max(0, found.start() - 9):found.start()].endswith("function "):
            continue
        given = arguments(text, found.end())
        which = {"select": 3, "button": 2}.get(found[1], 0)
        if len(given) > which:
            for words in spoken(given[which]):
                add(words, KIND[found[1]], found.start())
    for found in re.finditer(r"<button\b(.*?)</button>", text, re.S):
        label = re.search(r'aria-label="([^"<>]*?)"', found[1])
        shown = re.sub(r"<[^>]*>", " ", ">".join(found[1].split(">")[1:]))
        words = re.sub(r"\s+", " ", re.sub(r"['\"]\s*\+.*?\+\s*['\"]", "…", shown, flags=re.S)).strip(" '\"+\\")
        said = label[1] if label else words
        if re.search(r"[A-Za-z]{2}", said) and len(said) < 60 and not re.search(r"[+(){};=]", said):
            add(said, "button", found.start())
    if not name.endswith(".html"):
        for found in SET.finditer(text):
            for words in spoken(value(text, found.end())):
                add(words, "label", found.start())
        for found in CHOICE.finditer(text):
            add(found[1], "choice", found.start())
        for found in NAMES.finditer(text):
            for words in re.findall(r"'([^']+)'", found[1]):
                add(words, "choice", found.start())
    named = {(words, function) for words, kind, function in out if kind != "label"}
    return list(dict.fromkeys(row for row in out if row[1] != "label" or (row[0], row[2]) not in named))


def problems():
    placed = {name for _, _, _, names in SCREENS for name in names.split()}
    return [filename(name) + " is in a screen but is not a file" for name in sorted(placed) if not (UI / filename(name)).exists()]


def build():
    out = ["# Screens", "",
           "Which code draws what the owner sees. Search it for the words on a button, or for a screen's name.", "",
           "Generated by `python3 tools/screen_map.py`; change the page or that file, not this one. **In** is the file in `ui/` and "
           "the function there that makes the control. An ellipsis stands for words filled in while the page runs. Names of "
           "projects, agents and files are not listed, nor are controls without words.", "",
           "| Screen | Reached by | Open first |", "|---|---|---|"]
    out += ["| [" + name + "](#" + name.lower().replace(" ", "-") + ") | " + how + " | `ui/" + filename(files.split()[0]) + "` |"
            for name, how, _, files in SCREENS]
    for name, _, about, files in SCREENS:
        out += ["", "## " + name, "", about + " Files: " + ", ".join("`" + filename(f) + "`" for f in files.split()) + ".", ""]
        rows = {}
        for file in files.split():
            for words, kind, function in controls(file):
                rows.setdefault((words, kind), []).append("`" + filename(file) + "`" + (" " + function if function else ""))
        if rows:
            out += ["| Words | Kind | In |", "|---|---|---|"]
            out += ["| " + words.replace("|", "\\|") + " | " + kind + " | " + ", ".join(dict.fromkeys(where)) + " |"
                    for (words, kind), where in sorted(rows.items(), key=lambda r: (r[0][0].casefold(), r[0][1]))]
    return "\n".join(out) + "\n"


def main():
    wrong = problems()
    if wrong:
        sys.exit("\n".join(wrong))
    text = build()
    if "--check" in sys.argv[1:]:
        if not INDEX.exists() or INDEX.read_text(encoding="utf-8") != text:
            sys.exit("SCREENS.md is out of date. Run: python3 tools/screen_map.py")
        print("SCREENS.md is current.")
        return
    INDEX.write_text(text, encoding="utf-8")
    print("Wrote " + str(INDEX))


if __name__ == "__main__":
    main()
