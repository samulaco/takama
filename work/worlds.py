"""Worlds (open projects) and vault files: open, nest, rename and close a world; move, trash and copy files.

Main does these when the owner asks, and the owner from the page. Closing and copying need the owner's yes first.
Nothing is deleted, no protected, private or TAKAMA folder is touched, and every file change can be undone.
LOCK holds one world or file change at a time, from its check to its commit or move.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import errno
import functools
import hashlib
import os
import posixpath
import stat
import threading
from datetime import datetime, timezone
from pathlib import Path

from agents import read_scope
from core import studio_base
from work import worlds_base
from core import write_scope

COLORS = ("blue", "teal", "green", "gold", "orange", "red", "pink", "violet")
CLOSE_IT, KEEP_IT = "Close it", "Keep it open"
STATUS_FILES = 10        # newest files a status lists
WALK_LIMIT = 20000       # files checked inside a folder before a move
OPS_KEPT = 200
TRASH_ROOT = None        # set in tests; otherwise ~/.Trash
LOCK = threading.RLock()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _real(path):
    return Path(os.path.realpath(path))


def _folder_of(record):
    """The real folder of a world's record."""
    return _real(record.get("folder") or "/nonexistent")


def stable_color(world_id):
    """A world's colour until someone picks one."""
    return COLORS[int(hashlib.sha256(("color:" + world_id).encode("utf-8")).hexdigest(), 16) % len(COLORS)]


def _worlds(studio):
    return studio.store.tables.get("worlds", {})


def is_open(record):
    return record is not None and not record.get("closed")


def open_world(studio, world_id):
    """The record of an open world, or a ToolError. Never Main's own."""
    record = _worlds(studio).get(world_id)
    if world_id == worlds_base.DESK_WORLD or not is_open(record):
        raise studio_base.ToolError("unknown world: " + str(world_id))
    return record


def _rel(vault, folder):
    """A folder's vault-relative path, or None when it is outside the vault."""
    try:
        return Path(folder).resolve().relative_to(Path(vault).resolve()).as_posix()
    except (ValueError, OSError):
        return None


def _world_id_for(studio, vault, folder_rel):
    """The world on this folder, open or closed, or None."""
    for world_id, record in _worlds(studio).items():
        if world_id != worlds_base.DESK_WORLD and _rel(vault, record.get("folder", "")) == folder_rel:
            return world_id
    return None


# -- opening ---------------------------------------------------------------------------------------

def is_private(vault, folder_rel):
    """Whether a folder is inside one of the owner's private entries, which only the owner opens."""
    real = _real(vault)
    return any(read_scope._inside(real / folder_rel, p) for p in read_scope.for_agent(real, "main").private)


def open_project(studio, vault, folder, *, parent=None, by="Robin"):
    """Open a project, or a sub-project under its parent's world, which opens too. A folder that already has a world gets that
    one back, reopened. Returns ``(world_id, opened)``; ``opened`` is False when it was already open."""
    if not isinstance(folder, str) or not folder.strip():
        raise studio_base.ToolError("folder is the project's vault-relative folder, such as Projects/Tidewater/It's Late")
    folder = folder.strip().strip("/")
    if folder.endswith(".md"):
        folder = posixpath.dirname(folder)
    listing = {p["folder"]: p for p in worlds_base.list_projects(studio, vault)["projects"]}
    match = listing.get(folder)
    if match is None:
        raise studio_base.ToolError("no project at " + folder + ": a project folder holds its own note, "
                                   "<folder>/<folder name>.md (see list_projects)")
    vault_real = _real(vault)
    if read_scope._linked(vault_real, vault_real / folder) or not read_scope._inside(
            _real(vault_real / folder), vault_real / ("Projects" if folder != "Inbox" else "Inbox")):
        raise studio_base.ToolError(folder + " passes through a link or leaves the vault's Projects folder")
    if by != "Robin" and (is_private(vault, folder) or not folder.startswith("Projects/")):
        raise studio_base.ToolError(folder + " is one of Robin's private folders: only Robin opens it as a world")
    with LOCK:
        return _open_project(studio, vault, folder, match, parent=parent, by=by)


def _open_project(studio, vault, folder, match, *, parent, by):
    parent_id = None
    if match.get("parent"):
        parent_id, _ = open_project(studio, vault, match["parent"], by=by)
        try:
            parent_id = _nest_target(studio, parent_id, None)
        except studio_base.ToolError:
            parent_id = None
    if parent is not None:
        if parent_id is not None and parent != parent_id:
            raise studio_base.ToolError(folder + " lies inside " + match["parent"] + ", so it nests under that world")
        parent_id = _nest_target(studio, parent, None)
    existing = _world_id_for(studio, vault, folder)
    if existing is not None:
        record = _worlds(studio)[existing]
        if is_open(record):
            return existing, False
        changes = {**record, "closed": None}
        if parent_id is not None:
            changes["parent"] = parent_id
        identity = _identity(vault, folder)
        studio.store.commit({"worlds": {existing: changes}})
        studio.ensure_project_room(existing)
        _still(vault, folder, identity, studio, existing)
        studio.note(by + " reopened " + (record.get("name") or existing) + " as a world", world=existing)
        if parent_id:
            tell_parent(studio, parent_id)
        return existing, True
    world_id = worlds_base._unique_slug(_worlds(studio), match["name"])
    identity = _identity(vault, folder)
    studio.add_world(world_id, Path(vault) / folder, name=match["name"])
    if parent_id is not None:
        studio.store.commit({"worlds": {world_id: {**_worlds(studio)[world_id], "parent": parent_id}}})
    studio.ensure_project_room(world_id)
    _still(vault, folder, identity, studio, world_id)
    where = " inside " + (_worlds(studio)[parent_id].get("name") or parent_id) if parent_id else ""
    studio.note(by + " opened " + match["name"] + " as a world" + where, world=world_id)
    if parent_id:
        tell_parent(studio, parent_id)
    return world_id, True


def _identity(vault, folder):
    """The folder's (device, inode), reached without following links."""
    fd = _open_dir(_real(vault), _parts(folder))
    try:
        st = os.fstat(fd)
        return st.st_dev, st.st_ino
    finally:
        os.close(fd)


def _still(vault, folder, identity, studio, world_id):
    """After opening: the folder must still be the one that was checked, or the world is closed again."""
    try:
        same = _identity(vault, folder) == identity
    except (studio_base.ToolError, OSError):
        same = False
    if not same:
        studio.store.commit({"worlds": {world_id: {**_worlds(studio)[world_id], "closed": _now(), "parent": None}}})
        raise studio_base.ToolError(folder + " changed while it opened; TAKAMA closed it again. Check the folder.")


# -- nesting ---------------------------------------------------------------------------------------

def tell_parent(studio, parent_id):
    """Tell a world's working seats whose folders are whose after a world opened or moved inside it, and mark them to rest,
    so their next session reads with the new limits. Returns the seats marked."""
    text = "TAKAMA: the worlds around yours changed." + nesting_note(studio, parent_id)
    marked = []
    for seat in list(studio.agents().values()):
        if seat.get("world") != parent_id or seat.get("stopped") or seat.get("failed") or seat.get("retired"):
            continue
        studio.update(seat["id"], refresh=True)
        marked.append(seat["id"])
        try:
            if seat.get("parent") and seat["parent"] in studio.agents():
                studio.host_note(seat, text)
            else:
                room = studio.project_room(parent_id)
                if room:
                    studio.host_line(room, text, [seat["id"]])
        except Exception:
            pass
    return marked


def _nest_target(studio, parent, world_id):
    """Check that ``parent`` can hold this world: open, not nested itself, and one level deep."""
    target = open_world(studio, parent)
    if parent == world_id:
        raise studio_base.ToolError("a world can't sit inside itself")
    if target.get("parent"):
        raise studio_base.ToolError((target.get("name") or parent) + " is itself inside another world; "
                                   "worlds nest one level deep")
    if world_id is not None and any(r.get("parent") == world_id and is_open(r) for r in _worlds(studio).values()):
        raise studio_base.ToolError("this world holds other worlds, so it can't sit inside one")
    return parent


# -- editing ---------------------------------------------------------------------------------------

def edit_world(studio, world_id, changes, *, by="Robin"):
    """Rename, nest, un-nest (``parent`` None) or give a world a planet or colour."""
    with LOCK:
        updated = _edit_world(studio, world_id, changes, by=by)
    if updated.get("parent") and "parent" in changes:
        tell_parent(studio, updated["parent"])
    return updated


def _edit_world(studio, world_id, changes, *, by):
    record = open_world(studio, world_id)
    if not isinstance(changes, dict) or not changes:
        raise studio_base.ToolError("say what changes: name, parent, planet or color")
    bad = set(changes) - {"name", "parent", "planet", "color"}
    if bad:
        raise studio_base.ToolError("a world's name, parent, planet or color can change, not " + ", ".join(sorted(bad)))
    updated, said = dict(record), []
    if "name" in changes:
        name = " ".join(str(changes["name"] or "").split())
        if not worlds_base.PROJECT_NAME_RE.match(name):
            raise studio_base.ToolError("a world's name is 1-60 letters, digits, spaces or . _ ' & ( ) + -")
        updated["name"] = name
        said.append("renamed it " + name)
    if "parent" in changes:
        parent = changes["parent"] or None
        updated["parent"] = _nest_target(studio, parent, world_id) if parent else None
        said.append("put it inside " + (_worlds(studio)[parent].get("name") or parent) if parent else "took it out to the top")
    if "planet" in changes:
        if changes["planet"] not in worlds_base.PLANETS:
            raise studio_base.ToolError("planet is one of " + ", ".join(worlds_base.PLANETS))
        updated["planet"] = changes["planet"]
        said.append("gave it a new planet")
    if "color" in changes:
        if changes["color"] not in COLORS:
            raise studio_base.ToolError("color is one of " + ", ".join(COLORS))
        updated["color"] = changes["color"]
        said.append("made it " + changes["color"])
    studio.store.commit({"worlds": {world_id: updated}})
    studio.note(by + " " + " and ".join(said) + " (" + (record.get("name") or world_id) + ")", world=world_id)
    return updated


# -- closing ---------------------------------------------------------------------------------------

def close_world(studio, world_id, stop_seat, *, by="Robin", why=None):
    """Stop and retire a world's seats and take it off the Desk. Worlds inside it move out to the top. Its folder and
    conversations stay, and opening the folder again reopens it."""
    with LOCK:
        return _close_world(studio, world_id, stop_seat, by=by, why=why)


def _close_world(studio, world_id, stop_seat, *, by, why):
    """Every seat must stop first; one that won't leaves the world open."""
    record = open_world(studio, world_id)
    seats = [a for a in studio.agents().values() if a.get("world") == world_id and not a.get("retired")]
    for seat in seats:
        if not (seat.get("stopped") or seat.get("failed")):
            stop_seat(seat)
    for seat in seats:
        studio.update(seat["id"], retired=True, stopped=True, busy=False,
                      failed=seat.get("failed") or "retired: its world was closed")
    changes = {world_id: {**record, "closed": _now(), "parent": None}}
    for child_id, child in _worlds(studio).items():
        if child.get("parent") == world_id and is_open(child):
            changes[child_id] = {**child, "parent": None}
    studio.store.commit({"worlds": changes})
    studio.note(by + " closed " + (record.get("name") or world_id) + (": " + why if why else
                "; its folder and conversations stay"), world=world_id)
    return {"closed": world_id, "retired": [s["id"] for s in seats]}


def close_orphans(studio, stop_seat):
    """At start, close each world whose folder is gone and return the ids. When the vault or the folder's parent is missing
    too (a drive not there yet), nothing closes."""
    closed = []
    for world_id, record in list(_worlds(studio).items()):
        folder = Path(record.get("folder") or "/")
        if world_id == worlds_base.DESK_WORLD or not is_open(record) or folder.is_dir():
            continue
        if studio.vault is None or not Path(studio.vault).is_dir() or not folder.parent.is_dir():
            continue
        try:
            close_world(studio, world_id, stop_seat, by="TAKAMA", why="its folder is gone (moved, or in the Trash)")
            closed.append(world_id)
        except studio_base.ToolError:
            pass
    return closed


def nesting_note(studio, world_id):
    """What a seat of a nested world, or of one with sub-worlds, is told: whose folders are whose."""
    table = _worlds(studio)
    record = table.get(world_id) or {}

    def label(r):
        rel = _rel(studio.vault, r.get("folder", "")) if studio.vault is not None else None
        return (r.get("name") or "") + (" (" + rel + ")" if rel else "")

    lines = []
    parent = table.get(record.get("parent") or "")
    if is_open(parent):
        lines.append("This project is a sub-project of " + label(parent) + ". That world's other folders "
                     "belong to its PM: read them when useful, don't change them.")
    children = [r for r in table.values() if r.get("parent") == world_id and is_open(r)]
    if children:
        lines.append("Its sub-projects have their own worlds and PMs: " + "; ".join(label(r) for r in children) +
                     ". Don't write in their folders; ask Main to pass anything on to their PM.")
    return ("\n\n" + " ".join(lines)) if lines else ""


# -- a project's status ----------------------------------------------------------------------------

def _hidden_meta(parts):
    """Whether a path is in a world's conversations or held takes, in any letter case."""
    folded = [str(p).casefold() for p in parts]
    return any(a == "takama" and b in ("threads", "held") for a, b in zip(folded, folded[1:]))


def project_status(studio, vault, world_or_folder):
    """A project's note, handoffs and newest files, each with when it last changed. Paths and dates only, and only for a
    folder under Projects that is not private or TAKAMA's."""
    record = _worlds(studio).get(world_or_folder)
    folder_rel = _rel(vault, record["folder"]) if record else str(world_or_folder or "").strip().strip("/")
    sight = read_scope.for_agent(vault, "main")
    vault_real = _real(vault)
    root = _real(vault_real / folder_rel) if folder_rel else None
    if root is None or not root.is_dir() or not read_scope._inside(root, vault_real / "Projects") \
            or read_scope._linked(vault_real, vault_real / folder_rel) or _hidden_meta(root.relative_to(vault_real).parts) \
            or any(read_scope._inside(root, p) for p in sight.private):
        raise studio_base.ToolError("no project folder at " + str(world_or_folder))

    def stamp(path):
        return datetime.fromtimestamp(path.lstat().st_mtime, timezone.utc).isoformat(timespec="minutes")

    def shown(path):
        return not path.is_symlink() and not any(read_scope._inside(path, p) for p in sight.private)

    note = root / (root.name + ".md")
    newest = []
    for here, dirs, files in os.walk(root):
        here_path = Path(here)
        dirs[:] = [d for d in dirs if not d.startswith(".") and not _hidden_meta((here_path.name, d))
                   and not any(read_scope._inside(here_path / d, p) for p in sight.private)]
        for name in files:
            path = here_path / name
            if name.startswith(".") or not shown(path):
                continue
            try:
                newest.append({"path": path.relative_to(vault_real).as_posix(), "modified": stamp(path)})
            except (ValueError, OSError):
                continue
    newest.sort(key=lambda i: i["modified"], reverse=True)
    handoffs = [i for i in newest if i["path"].endswith("/handoff.md")]
    return {"folder": folder_rel,
            "note": {"path": folder_rel + "/" + note.name, "modified": stamp(note)} if note.is_file() and shown(note) else None,
            "handoffs": handoffs[:6], "newest": newest[:STATUS_FILES],
            "say": "Tell Robin how recent your information is. A note older than the newest files may be behind."}


# -- moving and trashing ---------------------------------------------------------------------------

def _vault_path(vault, rel, *, must_exist, verb="move", verbs="moves"):
    """The checks every move, trash and copy starts with: a visible vault path, no link on it, not protected, TAKAMA's or
    holding private files. Returns ``(normalized, full, scope)``."""
    if not isinstance(rel, str) or not rel.strip() or "\0" in rel or "\\" in rel:
        raise studio_base.ToolError("give a vault-relative path")
    rel = rel.strip().strip("/")
    normalized = posixpath.normpath(rel)
    if normalized.startswith("..") or normalized.startswith("/") or normalized == "." or \
            any(part.startswith(".") for part in normalized.split("/")):
        raise studio_base.ToolError("TAKAMA " + verbs + " only visible files inside the vault")
    vault_real = _real(vault)
    if read_scope._linked(vault_real, vault_real / normalized) or (vault_real / normalized).is_symlink():
        raise studio_base.ToolError("TAKAMA doesn't " + verb + " links or paths through them")
    full = _real(vault_real / normalized)
    if not read_scope._inside(full, vault_real) or full == vault_real:
        raise studio_base.ToolError("that path leads outside the vault")
    if must_exist and not full.exists():
        raise studio_base.ToolError("nothing at " + normalized)
    scope = write_scope.WriteScope(vault_real, [])
    if scope.tier(full) is not None:
        raise studio_base.ToolError(normalized + " is protected or TAKAMA's own: only Robin " + verbs + " it")
    private = read_scope.for_agent(vault_real, "main").private
    if any(read_scope._inside(full, p) or read_scope._inside(p, full) for p in private):
        raise studio_base.ToolError(normalized + " holds Robin's private files: only Robin " + verbs + " it")
    return normalized, full, scope


def _check(vault, rel, studio, *, must_exist=True):
    """``_vault_path``, and also not part of an open world. Protected files inside refuse it, except a closed world's own."""
    normalized, full, scope = _vault_path(vault, rel, must_exist=must_exist)
    for world_id, record in _worlds(studio).items():
        folder = _folder_of(record)
        if is_open(record) and (read_scope._inside(folder, full) or read_scope._inside(full, folder / "TAKAMA")):
            raise studio_base.ToolError(normalized + " is " + ("inside " if folder != full else "") + "the open world "
                                       + (record.get("name") or world_id) + ": close the world first")
    if full.is_dir():
        # A closed world's conversations and held takes may go
        closed = [_folder_of(r) / "TAKAMA" / meta
                  for r in _worlds(studio).values() if r.get("closed") for meta in ("threads", "held")]
        count = 0
        for here, dirs, files in os.walk(full):
            for name in dirs + files:
                count += 1
                if count > WALK_LIMIT:
                    raise studio_base.ToolError(normalized + " is too large to move here; ask Robin")
                inner = Path(here) / name
                tier = scope.tier(inner)
                exempt = tier == "never" and any(read_scope._inside(inner, c) for c in closed) and not any(
                    part.casefold() in write_scope.NEVER_FOLDED or part.casefold().startswith(".env")
                    for part in inner.relative_to(full).parts)
                if tier is not None and not exempt:
                    raise studio_base.ToolError(normalized + " holds protected files: only Robin moves it")
    return normalized, full


def _record_op(studio, op):
    """Keep a file change for Undo; the oldest past OPS_KEPT is dropped. Returns its id."""
    seq = studio.store.tables.get("settings", {}).get("file_op_seq", 0) + 1
    op_id = "fop_" + str(seq)
    changes = {"settings": {"file_op_seq": seq}, "file_ops": {op_id: {**op, "id": op_id, "at": _now()}}}
    if seq > OPS_KEPT:
        changes["file_ops"]["fop_" + str(seq - OPS_KEPT)] = None
    studio.store.commit(changes)
    return op_id


# -- moves without links ---------------------------------------------------------------------------

RENAME_EXCL = 0x00000004   # macOS renameatx_np: fail if the name exists


@functools.lru_cache(maxsize=1)
def _renameatx():
    """macOS's ``renameatx_np``, or None elsewhere."""
    call = getattr(ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True), "renameatx_np", None)
    if call is not None:
        call.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        call.restype = ctypes.c_int
    return call


def _rename_excl(src_fd, src_name, dst_fd, dst_name):
    """Rename between two open folders, failing when the new name exists. Off macOS it checks first, then renames."""
    rename = _renameatx()
    if rename is None:
        try:
            os.lstat(dst_name, dir_fd=dst_fd)
            raise FileExistsError(dst_name)
        except FileNotFoundError:
            pass
        os.rename(src_name, dst_name, src_dir_fd=src_fd, dst_dir_fd=dst_fd)
        return
    if rename(src_fd, os.fsencode(src_name), dst_fd, os.fsencode(dst_name), RENAME_EXCL) != 0:
        err = ctypes.get_errno()
        if err == errno.EEXIST:
            raise FileExistsError(dst_name)
        raise OSError(err, os.strerror(err), dst_name)


def _open_dir(root, parts, *, create=False):
    """A descriptor for ``root``/``parts``, opened one name at a time, never through a link."""
    try:
        fd = os.open(str(root), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        raise studio_base.ToolError("TAKAMA doesn't move through links or missing folders: " + str(root))
    try:
        for part in parts:
            if create:
                try:
                    os.mkdir(part, 0o755, dir_fd=fd)
                except FileExistsError:
                    pass
            try:
                inner = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except OSError:
                raise studio_base.ToolError("TAKAMA doesn't move through links or missing folders: " + part)
            os.close(fd)
            fd = inner
        return fd
    except BaseException:
        os.close(fd)
        raise


def _anchored_move(src_root, src_parts, dst_root, dst_parts, *, create=False):
    """Move between folders held open, never a link and never over something, so a link swapped in after the check can't
    redirect it."""
    src_fd = _open_dir(src_root, src_parts[:-1])
    try:
        dst_fd = _open_dir(dst_root, dst_parts[:-1], create=create)
        try:
            if stat.S_ISLNK(os.lstat(src_parts[-1], dir_fd=src_fd).st_mode):
                raise studio_base.ToolError("TAKAMA doesn't move links")
            _rename_excl(src_fd, src_parts[-1], dst_fd, dst_parts[-1])
        finally:
            os.close(dst_fd)
    finally:
        os.close(src_fd)


def _follow_closed(studio, old, new):
    """A closed world's folder moved with its parent: keep its record on the folder."""
    changes = {}
    for world_id, record in _worlds(studio).items():
        folder = _folder_of(record)
        if record.get("closed") and read_scope._inside(folder, old):
            changes[world_id] = {**record, "folder": str(new / folder.relative_to(old)) if folder != old else str(new)}
    if changes:
        studio.store.commit({"worlds": changes})


def _parts(rel):
    return tuple(p for p in rel.split("/") if p)


def _bin(trash=None):
    return Path(trash) if trash is not None else Path(TRASH_ROOT) if TRASH_ROOT else Path.home() / ".Trash"


def move_path(studio, vault, src, dest, *, by="Main"):
    """Move a vault file or folder to another vault path, for the owner. The new place must be free."""
    with LOCK:
        src_rel, src_full = _check(vault, src, studio)
        dest_rel, dest_full = _check(vault, dest, studio, must_exist=False)
        if read_scope._inside(dest_full, src_full):
            raise studio_base.ToolError("a folder can't move inside itself")
        vault_real = _real(vault)
        try:
            _anchored_move(vault_real, _parts(src_rel), vault_real, _parts(dest_rel), create=True)
        except FileExistsError:
            raise studio_base.ToolError("something is already at " + dest_rel)
        except FileNotFoundError:
            raise studio_base.ToolError("nothing at " + src_rel)
        _follow_closed(studio, vault_real / src_rel, vault_real / dest_rel)
        op_id = _record_op(studio, {"kind": "move", "from": src_rel, "to": dest_rel, "by": by})
    studio.note(by + " moved " + src_rel + " to " + dest_rel, op=op_id)
    return {"moved": src_rel, "to": dest_rel, "undo": op_id}


def _into_trash(vault_real, rel, full, bin_root):
    """Move a checked vault path into TAKAMA's dated folder in the Trash, under a free name."""
    day_name = "TAKAMA " + datetime.now().strftime("%Y-%m-%d")
    name, n = full.name, 2
    while True:
        try:
            _anchored_move(vault_real, _parts(rel), bin_root, (day_name, name), create=True)
            return bin_root / day_name / name
        except FileExistsError:
            stem, dot, ext = full.name.partition(".")
            name = (stem + " " + str(n) + dot + ext) if dot and not full.is_dir() else (full.name + " " + str(n))
            n += 1
        except OSError as exc:
            if exc.errno == errno.EXDEV:
                raise studio_base.ToolError("the Trash is on another drive; TAKAMA moves nothing across drives")
            raise


def trash_path(studio, vault, rel, *, by="Main", trash=None):
    """Put a vault file or folder in the macOS Trash, for the owner."""
    with LOCK:
        rel, full = _check(vault, rel, studio)
        bin_root = _bin(trash)
        target = _into_trash(_real(vault), rel, full, bin_root)
        op_id = _record_op(studio, {"kind": "trash", "from": rel, "to": str(target), "bin": str(bin_root), "by": by})
    studio.note(by + " put " + rel + " in the Trash", op=op_id)
    return {"trashed": rel, "undo": op_id}


# -- undo ------------------------------------------------------------------------------------------

def undo(studio, vault, op_id, *, by="Robin"):
    """Put a moved or trashed path back, or a copy in the Trash. Both ends are checked again, as for a new move."""
    with LOCK:
        op = studio.store.tables.get("file_ops", {}).get(op_id)
        if op is None:
            raise studio_base.ToolError("unknown file change")
        if op.get("undone"):
            raise studio_base.Conflict("this change was already undone")
        if op["kind"] == "copy":
            return _undo_copy(studio, vault, op_id, op, by=by)
        vault_real = _real(vault)
        back_rel, _ = _check(vault, op["from"], studio, must_exist=False)
        if op["kind"] == "move":
            now_rel, _ = _check(vault, op["to"], studio)
            src_root, src_parts = vault_real, _parts(now_rel)
        else:
            bin_root, now = Path(op.get("bin") or _bin()), Path(op["to"])
            if now.parent.parent != bin_root or not now.parent.name.startswith("TAKAMA "):
                raise studio_base.Conflict("that isn't in TAKAMA's part of the Trash")
            src_root, src_parts = bin_root, (now.parent.name, now.name)
        try:
            _anchored_move(src_root, src_parts, vault_real, _parts(back_rel), create=True)
            if op["kind"] == "move":
                _follow_closed(studio, vault_real / now_rel, vault_real / back_rel)
        except FileExistsError:
            raise studio_base.Conflict("something new is at " + back_rel + "; move it first")
        except FileNotFoundError:
            raise studio_base.Conflict("it is no longer at " + (op["to"] if op["kind"] == "move" else "the Trash"))
        studio.store.commit({"file_ops": {op_id: {**op, "undone": _now()}}})
    studio.note(by + " put " + back_rel + " back")
    return {"restored": back_rel}


def recent_ops(studio, limit=12):
    ops = [o for o in studio.store.tables.get("file_ops", {}).values() if not o.get("undone")]
    ops.sort(key=lambda o: int(o["id"].split("_")[1]), reverse=True)
    return [{"id": o["id"], "kind": o["kind"], "from": o["from"], "to": o["to"] if o["kind"] in ("move", "copy") else None,
             "by": o.get("by"), "at": o["at"]} for o in ops[:limit]]


# -- copying into a project ------------------------------------------------------------------------

COPY_IT, DONT_COPY = "Copy it", "Don't copy"
COPY_MAX_FILES = 5000
COPY_MAX_BYTES = 2 * 1024 ** 3   # 2 GB
COPY_CHUNK = 1024 * 1024


def size_words(n):
    for unit, step in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if n >= step:
            return ("%.1f" % (n / step)).rstrip("0").rstrip(".") + " " + unit
    return str(n) + (" byte" if n == 1 else " bytes")


def _copy_destination(studio, vault, dest):
    """Where a copy may land: a free path inside an open world's folder, never Main's or a TAKAMA folder. Kept apart from a
    move's rule, so neither loosens the other. Returns ``(normalized, full, world_id)``."""
    normalized, full, _ = _vault_path(vault, dest, must_exist=False, verb="copy", verbs="copies")
    vault_real = _real(vault)
    if os.path.lexists(vault_real / normalized):
        raise studio_base.ToolError("something is already at " + normalized + ": TAKAMA copies only to a new place, "
                                   "never over or into what is there")
    best = None
    for world_id, record in _worlds(studio).items():
        if world_id == worlds_base.DESK_WORLD or not is_open(record):
            continue
        folder = _folder_of(record)
        if read_scope._inside(full, folder) and full != folder and (best is None or read_scope._inside(folder, best[1])):
            best = (world_id, folder)
    if best is None:
        raise studio_base.ToolError(normalized + " is not inside an open project: a copy goes into an open project's folder")
    world_id, folder = best
    inner = full.relative_to(folder).parts
    if inner and inner[0].casefold() == "takama":
        raise studio_base.ToolError(normalized + " is inside the project's TAKAMA folder, which only TAKAMA writes")
    return normalized, full, world_id


def _copy_source(vault, src):
    """What would be copied, with a fingerprint. A link, a protected file or anything but plain files and folders refuses the
    whole copy; hidden files are left out and counted."""
    normalized, full, scope = _vault_path(vault, src, must_exist=True, verb="copy", verbs="copies")
    if not (full.is_file() or full.is_dir()):
        raise studio_base.ToolError(normalized + " is not a plain file or folder")
    root = os.lstat(full)
    files, folders, total, hidden, prints = 0, 0, 0, 0, []

    def take(path, st):
        nonlocal files, total
        files += 1
        total += st.st_size
        if files > COPY_MAX_FILES or total > COPY_MAX_BYTES:
            raise studio_base.ToolError(normalized + " is too large to copy here (the limit is "
                                       + format(COPY_MAX_FILES, ",") + " files and " + size_words(COPY_MAX_BYTES)
                                       + "). Robin can copy it in Finder.")
        prints.append((path, st.st_size, st.st_mtime_ns))

    if full.is_file():
        take(".", root)
    else:
        for here, dirs, names in os.walk(full, followlinks=False):
            here_path = Path(here)
            kept = []
            for name in sorted(dirs) + sorted(names):
                if name.startswith("."):
                    hidden += 1
                    continue
                path = here_path / name
                inner = path.relative_to(full).as_posix()
                st = os.lstat(path)
                if stat.S_ISLNK(st.st_mode):
                    raise studio_base.ToolError(normalized + " has a link inside (" + inner + "): TAKAMA copies no links "
                                               "and follows none, so nothing was copied")
                if scope.tier(path) is not None:
                    raise studio_base.ToolError(normalized + " holds protected or TAKAMA files (" + inner + "): only Robin copies it")
                if stat.S_ISDIR(st.st_mode):
                    if name in dirs:
                        kept.append(name)
                        folders += 1
                        prints.append((inner + "/", 0, 0))
                elif stat.S_ISREG(st.st_mode):
                    take(inner, st)
                else:
                    raise studio_base.ToolError(normalized + " holds something that is not a plain file (" + inner + ")")
            dirs[:] = kept
    digest = hashlib.sha256(repr((root.st_dev, root.st_ino, sorted(prints))).encode("utf-8")).hexdigest()
    return {"from": normalized, "folder": full.is_dir(), "files": files, "folders": folders, "bytes": total,
            "hidden_left_out": hidden, "fingerprint": digest}


def copy_plan(studio, vault, src, dest):
    """Everything the owner's card names, checked now. Nothing is written."""
    source = _copy_source(vault, src)
    dest_rel, dest_full, world_id = _copy_destination(studio, vault, dest)
    if read_scope._inside(dest_full, _real(_real(vault) / source["from"])):
        raise studio_base.ToolError("a folder can't be copied inside itself")
    return {**source, "to": dest_rel, "world": world_id}


def copy_question(studio, plan):
    """The card's words: what, from where, into which project and how much."""
    record = _worlds(studio).get(plan["world"]) or {}
    what = ("the folder " if plan["folder"] else "the file ") + plan["from"]
    amount = (format(plan["files"], ",") + (" file" if plan["files"] == 1 else " files") + ", " if plan["folder"] else "") \
        + size_words(plan["bytes"])
    left = (" " + str(plan["hidden_left_out"]) + " hidden " + ("file is" if plan["hidden_left_out"] == 1 else "files are")
            + " left out.") if plan["hidden_left_out"] else ""
    return ("Copy " + what + " into " + (record.get("name") or plan["world"]) + ", as " + plan["to"] + "? "
            + amount + "." + left + " The original stays as it is. Undo puts the copy in the Trash.")


def copy_path(studio, vault, plan, *, by="Main", approved_by="Robin"):
    """Make the copy the owner approved. If the source, the destination or the world changed since the card, nothing is
    copied."""
    with LOCK:
        try:
            now = copy_plan(studio, vault, plan["from"], plan["to"])
        except studio_base.ToolError as exc:
            raise studio_base.Conflict("Nothing was copied: " + str(exc))
        if now["fingerprint"] != plan["fingerprint"] or now["world"] != plan["world"]:
            raise studio_base.Conflict("Nothing was copied: " + plan["from"] + " changed since Robin approved the copy. "
                                      "Ask again, so the card shows what is there now.")
        vault_real = _real(vault)
        dest_parts = _parts(now["to"])
        identity = _stream_copy(vault_real, _parts(now["from"]), now["folder"], vault_real, dest_parts)
        op_id = _record_op(studio, {"kind": "copy", "from": now["from"], "to": now["to"], "by": by,
                                    "approved_by": approved_by, "identity": list(identity),
                                    "files": now["files"], "bytes": now["bytes"]})
    studio.note(by + " copied " + now["from"] + " to " + now["to"] + " (" + size_words(now["bytes"]) + ", "
                + approved_by + " approved)", world=now["world"], op=op_id)
    return {"copied": now["from"], "to": now["to"], "files": now["files"], "bytes": now["bytes"], "undo": op_id}


# -- making the copy -------------------------------------------------------------------------------

def _stream_copy(src_root, src_parts, is_dir, dst_root, dst_parts):
    """Copy between folders held open, without following links or overwriting. After a failure the part made so far goes to
    the Trash. Returns the copy's (device, inode)."""
    src_fd = _open_dir(src_root, src_parts[:-1])
    try:
        dst_fd = _open_dir(dst_root, dst_parts[:-1], create=True)
        try:
            made = [False]   # whether the new top folder or file exists
            try:
                if is_dir:
                    os.mkdir(dst_parts[-1], 0o755, dir_fd=dst_fd)
                    made[0] = True
                    _copy_tree(src_fd, src_parts[-1], dst_fd, dst_parts[-1])
                else:
                    _copy_file(src_fd, src_parts[-1], dst_fd, dst_parts[-1], made=made)
                st = os.lstat(dst_parts[-1], dir_fd=dst_fd)
                return st.st_dev, st.st_ino
            except FileExistsError:
                if not made[0]:
                    raise studio_base.Conflict("Nothing was copied: something appeared at " + "/".join(dst_parts)
                                              + " meanwhile")
                raise _partial(dst_root, dst_parts, "a name inside it was taken meanwhile")
            except studio_base.ToolError as exc:
                if made[0]:
                    raise _partial(dst_root, dst_parts, str(exc))
                raise
            except OSError as exc:
                if made[0]:
                    raise _partial(dst_root, dst_parts, exc.strerror or type(exc).__name__)
                raise studio_base.Conflict("Nothing was copied: " + (exc.strerror or type(exc).__name__))
        finally:
            os.close(dst_fd)
    finally:
        os.close(src_fd)


def _partial(dst_root, dst_parts, why):
    """Trash a copy that stopped halfway, and word the refusal."""
    rel = "/".join(dst_parts)
    try:
        _into_trash(dst_root, rel, dst_root / rel, _bin())
        where = "; the part already copied is in the Trash"
    except Exception:
        where = "; a part may be left at " + rel
    return studio_base.Conflict("The copy stopped (" + why + ")" + where + ". The original is unchanged.")


def _copy_file(src_dir, name, dst_dir, new_name, made=None):
    """One file, streamed into a new name; ``made[0]`` turns True once that file exists."""
    src = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=src_dir)
    try:
        st = os.fstat(src)
        if not stat.S_ISREG(st.st_mode):
            raise studio_base.ToolError(name + " is not a plain file")
        dst = os.open(new_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=dst_dir)
        if made is not None:
            made[0] = True
        try:
            while True:
                chunk = os.read(src, COPY_CHUNK)
                if not chunk:
                    break
                view = memoryview(chunk)
                while view:
                    view = view[os.write(dst, view):]
            try:
                os.utime(dst, ns=(st.st_atime_ns, st.st_mtime_ns))
            except (OSError, NotImplementedError):
                pass
        finally:
            os.close(dst)
    finally:
        os.close(src)


def _copy_tree(src_parent, name, dst_parent, new_name):
    """A folder's visible files and folders, copied one by one."""
    src = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=src_parent)
    try:
        dst = os.open(new_name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dst_parent)
        try:
            for entry in sorted(os.listdir(src)):
                if entry.startswith("."):
                    continue
                st = os.lstat(entry, dir_fd=src)
                if stat.S_ISLNK(st.st_mode):
                    raise studio_base.ToolError("a link appeared inside (" + entry + ")")
                if stat.S_ISDIR(st.st_mode):
                    os.mkdir(entry, 0o755, dir_fd=dst)
                    _copy_tree(src, entry, dst, entry)
                elif stat.S_ISREG(st.st_mode):
                    _copy_file(src, entry, dst, entry)
                else:
                    raise studio_base.ToolError(entry + " is not a plain file")
        finally:
            os.close(dst)
    finally:
        os.close(src)


def _undo_copy(studio, vault, op_id, op, *, by):
    """Put a copy in the Trash, only if it is still the very file or folder that was made."""
    try:
        rel, full, _ = _vault_path(vault, op["to"], must_exist=True)
    except studio_base.ToolError as exc:
        raise studio_base.Conflict("the copy can't go to the Trash: " + str(exc))
    vault_real = _real(vault)
    st = os.lstat(vault_real / rel)
    if [st.st_dev, st.st_ino] != list(op.get("identity") or []):
        raise studio_base.Conflict("something else is at " + rel + " now, not the copy TAKAMA made; it stays")
    bin_root = _bin()
    target = _into_trash(vault_real, rel, full, bin_root)
    studio.store.commit({"file_ops": {op_id: {**op, "undone": _now(), "trashed_to": str(target)}}})
    studio.note(by + " put the copy at " + rel + " in the Trash; the original " + op["from"] + " is unchanged")
    return {"trashed": rel, "copy_of": op["from"]}
