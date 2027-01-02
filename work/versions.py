"""The owner edits a file in Aki: every save is a new file beside the original, never written over it.

``Notes.md`` becomes ``Notes-v2.md``; ``viewer.version_stem`` groups the two as versions of one thing.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from work import annotations as annotations_mod
from work import worlds_base
from work import viewer as viewer_mod
from core.studio_base import Conflict, ToolError

MAX_BODY = 2 * 1024 * 1024   # bytes in one request
MAX_TEXT = 1024 * 1024       # bytes of the saved text
WRITING = (".md", ".markdown", ".txt")
NUMBER = re.compile(r"(?i)[\s._-]+v(\d+)$")


def _next_path(full, suffix=None, family=()):
    """The next free ``-vN`` name. ``suffix`` is the new version's own ending when it differs; numbers used by either ending,
    or by any in ``family``, are passed over."""
    match = NUMBER.search(full.stem)
    base = full.stem[:match.start()] if match else full.stem
    taken = [int(match.group(1)) if match else 1]
    ending = suffix or full.suffix
    endings = {full.suffix.lower(), ending.lower(), *family}
    for child in full.parent.iterdir():
        other = NUMBER.search(child.stem)
        if other and child.suffix.lower() in endings and child.stem[:other.start()].lower() == base.lower():
            taken.append(int(other.group(1)))
    return full.with_name(f"{base}-v{max(taken) + 1}{ending}")


def save(studio, viewer, body):
    """``{path, text, hash}`` -> ``{path, from, hash}``. ``hash`` must still be the file's version."""
    if set(body) != {"path", "text", "hash"} or not all(isinstance(v, str) for v in body.values()):
        raise ToolError("give path, text and hash")
    try:
        data = body["text"].encode("utf-8")
    except UnicodeError:
        raise ToolError("the text is not valid UTF-8")
    if len(data) > MAX_TEXT:
        raise ToolError("this text is too long to save here (1 MB at most)")
    return keep(studio, viewer, body["path"], body["hash"], WRITING, lambda full: data)


def keep(studio, viewer, path, shown, kinds, make, suffix=None, family=()):
    """Write ``make(full)`` as the next version of ``path``. ``shown`` is the version the page had open; if the file changed
    since, or its project is closed, nothing is written."""
    if viewer is None or studio.vault is None:
        raise ToolError("editing needs a vault")
    try:
        full = viewer.resolve(path)
    except viewer_mod.ViewerError as exc:
        raise ToolError(str(exc))
    rel = viewer.rel(full)
    if full.suffix.lower() not in kinds:
        raise ToolError("this kind of file can't be edited here")
    world = worlds_base.world_for_path(studio, studio.vault, rel)
    if world is None or studio.store.tables["worlds"][world].get("closed"):
        raise ToolError("open this file's project in TAKAMA before editing it")
    folder = Path(os.path.realpath(studio.store.tables["worlds"][world]["folder"]))
    if full.relative_to(folder).parts[0].lower() == "takama":
        raise ToolError("TAKAMA keeps this file itself")
    if annotations_mod.content_hash(full) != shown:
        raise Conflict("This file changed since you opened it. Copy your text, then open it again.")
    data = make(full)
    for _ in range(20):
        target = _next_path(full, suffix, family)
        try:
            with open(target, "xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
        except FileExistsError:
            continue
        studio.note("Robin saved " + target.name, world=world)
        return {"path": viewer.rel(target), "from": rel, "hash": annotations_mod.content_hash(target)}
    raise Conflict("could not find a free version name")
