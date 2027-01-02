"""Names and folders of projects: what a new one may be called, its id, and which folders are projects."""
from __future__ import annotations

import re
from pathlib import Path

PLANETS = ["planet-ringed-takama", "planet-cratered-takama", "planet-banded-takama",
          "planet-ocean-takama", "planet-lagoon-v2", "planet-dune-v2"]
DESK_WORLD = "desk"  # Main's own hidden world
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def list_projects(studio, vault):
    """Projects in the Projects folder or in a category there, each followed by its direct sub-projects, then Inbox. A project
    holds its own note, ``<name>/<name>.md``; a category does not."""
    vault = Path(vault)
    worlds = studio.store.tables.get("worlds", {})
    out = []

    def directories(folder):
        if folder.is_symlink() or not folder.is_dir():
            return
        for entry in sorted(folder.iterdir(), key=lambda p: p.name):
            if not entry.name.startswith(".") and not entry.is_symlink() and entry.is_dir():
                yield entry

    def has_project_note(folder):
        note = folder / (folder.name + ".md")
        return not note.is_symlink() and note.is_file()

    def add_project(folder, parent=None):
        relative = folder.relative_to(vault).as_posix()
        row = {"folder": relative, "name": folder.name,
               "world": _world_for_folder(worlds, vault, relative)}
        if parent is not None:
            row["parent"] = parent
        out.append(row)
        return relative

    for entry in directories(vault / "Projects"):
        candidates = (entry,) if has_project_note(entry) else directories(entry)
        for project in candidates:
            if project.name == "TAKAMA" and project != entry:
                continue
            if not has_project_note(project):
                continue
            parent = add_project(project)
            for sub in directories(project):
                if sub.name != "TAKAMA" and has_project_note(sub):
                    add_project(sub, parent)
    out.append({"folder": "Inbox", "name": "Inbox", "world": _world_for_folder(worlds, vault, "Inbox")})
    return {"projects": out}


def _world_for_folder(worlds, vault, folder_rel):
    """The open world on this folder, or None."""
    absolute = str(Path(vault) / folder_rel)
    for world_id, record in worlds.items():
        if record.get("folder") == absolute and not record.get("closed"):
            return world_id
    return None


def _slugify(name):
    return _SLUG_RE.sub("-", name.lower()).strip("-") or "world"


def _unique_slug(worlds, name):
    base = _slugify(name)
    if base not in worlds:
        return base
    n = 2
    while (base + "-" + str(n)) in worlds:
        n += 1
    return base + "-" + str(n)


PROJECT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._'&()+-]{0,59}$")


def world_for_path(studio, vault, path):
    """The world whose folder holds this vault-relative path, or None. Never Main's."""
    absolute = str(Path(vault) / path)
    for world_id, record in studio.store.tables.get("worlds", {}).items():
        folder = record.get("folder") or ""
        if world_id != DESK_WORLD and (absolute == folder or absolute.startswith(folder.rstrip("/") + "/")):
            return world_id
    return None
