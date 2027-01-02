#!/usr/bin/env python3
"""Builds CODE_MAP.md from the code, so the map cannot fall behind it.

    python3 tools/code_map.py [--check]      --check only says whether the map is current

A file's line is its own first sentence. A new host module needs that and a folder; a new page file needs that and a
place in ``PAGE``.
"""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "CODE_MAP.md"
LARGE = 400  # lines; above this the map lists sections

# Each folder uses only the ones before it. Its line in the map is the docstring of its __init__.py.
LAYERS = ["core", "agents", "work", "studio", "tables", "resident", "server"]
# At the top because something outside runs them by path. Each counts as part of the layer named here.
RUN_BY_PATH = {"takama_mcp": "agents", "takama_signal": "agents", "takama_step": "agents", "takama_agy_hooks": "agents", "takama_forward": "agents",
               "scope_hook": "agents", "usage": "agents", "doctor": "server", "start": "server", "host": "server"}
PAGE = [
    ("Shell and shared parts", "`space.html`. Navigation, windows, small shared pieces and the drawn figures.",
     "space opening surface panel access closing budgets terminals terminal-ask cosmos planets astronaut astronaut-mesh wall-order"),
    ("Main, Main Group and Worlds", "Main Group, a conversation and what it shows, and a project from the inside.",
     "group group-message group-write group-since group-model main-panel activity-model project-edit pause dock chat thread-list earlier crew-model here pointing pointing-model seat plan-left plan-model slash slash-model agent-settings lookups library room "
     "floors world-ties overview mood mood-model waiting waiting-model hermes views views-model agreed"),
    ("Canvas", "The board, what stands on it, and the editors.",
     "work board board-model board-kit board-view board-sight board-tools board-selection board-objects board-dated dated-model board-edits board-agents board-gestures board-keys objects draw diagram diagram-model notes notes-model notes-list notes-board notes-file journal shelf doctools files redline picture writer marks line line-model "
     "replay replay-model"),
    ("Explore", "The Open Studio, Hotaru's moon, the Playground and Inspiration.",
     "commons commons-model discover inspiration playground playground-scene hotaru hotaru-model moon moon-rail moon-thoughts moon-notes moon-taste moon-mind moon-talk"),
    ("Shared scripts and Terminals", "Requests to the host, words and Markdown, and `term.html`, described in [ui/README.md](ui/README.md).",
     "api model markdown term"),
]
# Where to start for a kind of change.
START = [
    ("What an agent may read or write", "grants read_scope write_scope scope_hook"),
    ("A tool agents can call", "takama_mcp studio"),
    ("A request the page makes", "host_base host_http host_owner owner_api"),
    ("How an agent starts, or what it is told", "launch packets providers"),
    ("What Group shows for a project", "cards group page_pictures ui/group"),
    ("The owner's notes on files and boards", "owner_notes annotations page_notes ui/notes ui/notes-file"),
    ("Something waiting for the owner", "owner_api waiting open_questions screen ui/waiting-model ui/terminal-ask"),
    ("Takes: their numbers, and the one the owner picks", "takes studio_reports"),
    ("Rooms: who is asked, and when answers show", "studio_rooms studio"),
    ("A full context, a handoff, a seat waking", "host_seats charter"),
    ("Something on the canvas", "spatial spatial_base dated_boards ui/board ui/board-objects ui/objects"),
    ("What agents may look up online", "lookups research ui/lookups"),
    ("Hotaru", "resident resident_mind resident_self resident_trail ui/hotaru"),
    ("A new brand of agent", "provider_registry providers grants"),
]


def host_files():
    """Module name -> path, for everything the host runs."""
    found = [p for folder in LAYERS for p in (ROOT / folder).glob("*.py") if p.name != "__init__.py"]
    return {p.stem: p for p in sorted([*found, *ROOT.glob("*.py")])}


def page_files():
    return {p.stem: p for p in sorted((ROOT / "ui").glob("*.js"))}


def about(text):
    """A Python file's docstring, or ''."""
    return ast.get_docstring(ast.parse(text)) or ""


def layer(path):
    return RUN_BY_PATH.get(path.stem) if path.parent == ROOT else path.parent.name


def sentence(text):
    """The first sentence, on one line."""
    text = re.sub(r"\s+", " ", text).strip()
    found = re.match(r".{12,}?[.](?=\s|$)", text)
    return (found[0] if found else text).replace("|", "\\|")


def opening(text):
    """A page file's first comment."""
    text = re.sub(r"^['\"]use strict['\"];?\s*", "", text.lstrip())
    found = re.match(r"/\*+(.*?)\*/", text, re.S)
    if found:
        return found[1]
    found = re.match(r"(?:[ \t]*//[^\n]*\n)+", text)
    return re.sub(r"(?m)^[ \t]*//", " ", found[0]) if found else ""


def sections(text, mark):
    """The names in a file's section lines: ``# -- name -----`` or ``// -- name -----``."""
    found = re.findall(r"(?m)^[ \t]*" + re.escape(mark) + r" ?-- (.+?)(?: -{2,}.*)?$", text)
    return [name.strip(" -") for name in found if name.strip(" -")]


def imports(text, names):
    """The host modules a file imports, wherever in the file it does so."""
    used = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            used |= {alias.name.split(".")[-1] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            used |= {alias.name for alias in node.names} if node.module in LAYERS else {node.module.split(".")[-1]}
    return used & names


def problems():
    """Files with no sentence about themselves, no place, or a place entry with no file."""
    found = []
    host, page = host_files(), page_files()
    top = {p.stem for p in ROOT.glob("*.py")}
    found += [name + ".py is at the top but not in RUN_BY_PATH; put it in a folder" for name in sorted(top - set(RUN_BY_PATH))]
    found += [name + ".py is in RUN_BY_PATH but not at the top" for name in sorted(set(RUN_BY_PATH) - top)]
    placed = [name for _, _, names in PAGE for name in names.split()]
    found += [name + ".js has no group" for name in sorted(set(page) - set(placed))]
    found += [name + ".js is in a group but is not a file" for name in sorted(set(placed) - set(page))]
    found += [name + ".js is in two groups" for name in sorted({n for n in placed if placed.count(n) > 1})]
    for path in [*host.values(), *page.values()]:
        text = path.read_text(encoding="utf-8")
        if not (about(text) if path.suffix == ".py" else opening(text)).strip():
            found.append(path.name + " does not say what it does in its first lines")
    return found


def build():
    paths, page_paths = host_files(), page_files()
    host = {name: path.read_text(encoding="utf-8") for name, path in paths.items()}
    page = {name: path.read_text(encoding="utf-8") for name, path in page_paths.items()}
    tests = {p.stem: p.read_text(encoding="utf-8") for p in (ROOT / "tests").glob("test_*.py")}
    page_tests = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "ui" / "test").glob("*.test.*")}
    names = set(host)
    tested = {name: imports(text, names) for name, text in tests.items()}

    def where(name):
        return "`" + (name + ".js" if name.startswith("ui/") else str(paths[name].relative_to(ROOT))) + "`"

    out = ["# Code map", "",
           "Generated by `python3 tools/code_map.py`; change the code or that file, not this one. Search it for a file, a word or a "
           "section name, then open only what you need. [SCREENS.md](SCREENS.md) does the same for screens and buttons.", "",
           "Each folder uses only the folders before it: " + " → ".join("`" + name + "`" for name in LAYERS) + ". "
           "`tests/test_layers.py` checks that.", "",
           "**Tests** lists test files named after a module, or else up to three that import it. **Uses** lists the other host "
           "modules it imports.", "", "## Where to start", "", "| To change | Read |", "|---|---|"]
    out += ["| " + what + " | " + ", ".join(where(name) for name in files.split()) + " |" for what, files in START]
    long = []
    groups = [(name + "/", about((ROOT / name / "__init__.py").read_text(encoding="utf-8")),
               [n for n, p in paths.items() if p.parent == ROOT / name]) for name in LAYERS]
    groups.append(("Run by path", "At the top because something outside runs them by path: agents already set up, a launcher or "
                   "the owner.", sorted(RUN_BY_PATH)))
    for title, said, files in groups:
        out += ["", "## " + title, "", said, "", "| Module | Does | Uses | Tests |", "|---|---|---|---|"]
        for name in sorted(files):
            text = host[name]
            by = sorted(t for t in tests if t == "test_" + name) or sorted(t for t, used in tested.items() if name in used)[:3]
            uses = sorted(imports(text, names) - {name})
            out.append("| `" + name + ".py` | " + sentence(about(text)) + " | "
                       + ", ".join(uses) + " | " + (", ".join("`" + t + "`" for t in by) or "none by import") + " |")
            if text.count("\n") > LARGE:
                long.append((str(paths[name].relative_to(ROOT)), sections(text, "#")))
    for title, said, files in PAGE:
        out += ["", "## " + title, "", said, "", "| File in `ui/` | Does | Tests |", "|---|---|---|"]
        for name in sorted(files.split()):
            by = sorted(t for t, text in page_tests.items() if re.search(r"/" + re.escape(name) + r"\.js\b", text))[:3]
            out.append("| `" + name + ".js` | " + sentence(opening(page[name])) + " | " + ", ".join("`" + t + "`" for t in by) + " |")
            if page[name].count("\n") > LARGE:
                long.append(("ui/" + name + ".js", sections(page[name], "//")))
    out += ["", "## Inside the longer files", "",
            "Search the file for a section's name to go straight to it."]
    for name, inside in long:
        out += ["", "**`" + name + "`**: " + ("; ".join(inside) or "no named sections") + "."]
    return "\n".join(out) + "\n"


def main():
    wrong = problems()
    if wrong:
        sys.exit("\n".join(wrong))
    text = build()
    if "--check" in sys.argv[1:]:
        if not MAP.exists() or MAP.read_text(encoding="utf-8") != text:
            sys.exit("CODE_MAP.md is out of date. Run: python3 tools/code_map.py")
        print("CODE_MAP.md is current.")
        return
    MAP.write_text(text, encoding="utf-8")
    print("Wrote " + str(MAP))


if __name__ == "__main__":
    main()
