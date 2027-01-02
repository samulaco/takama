"""Local inspiration: pictures, documents and films an agent may already see, mixed afresh each day.

Only paths, never contents or copies. Each path passes both the agent's sight and the owner's viewer.
"""
from collections import deque
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import os

from agents import read_scope
from agents import resident_home
from tables import spatial_base

PAGE = 18
MAX_VISITS = 24000
DESIGN = "Areas/Design System"
KINDS = {".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
         ".gif": "image", ".avif": "image", ".svg": "image", ".heic": "image",
         ".pdf": "pdf", ".md": "note", ".mp4": "movie", ".mov": "movie", ".webm": "movie", ".m4v": "movie"}
EXCLUDED = {"takama", "explore", "code", "scripts", "node_modules", "vendor", "__pycache__",
            "build", "dist", "private", "scratch", "archive"}


def _clean(parts):
    return all(p and not p.startswith(".") and p.casefold() not in EXCLUDED for p in parts)


def _roots(studio, seat):
    """The folders this agent may look in. The design folder must be shared first, for Main too. Hotaru reading alone has
    only his own."""
    if not studio.vault or not isinstance(seat, dict):
        return []
    vault = Path(studio.vault).absolute()
    worlds = studio.store.tables.get("worlds", {})
    roots, alone = [], resident_home.alone(seat)
    if DESIGN in read_scope.load()[1] and not alone:
        roots.append((vault / DESIGN, "TAKAMA OS"))
    for key, world in worlds.items():
        if key == "desk" or world.get("closed") or (seat.get("role") != "main" and key != seat.get("world")
                                                         and (alone or not resident_home.is_resident(seat))):
            continue
        folder = world.get("folder")
        if not folder:
            continue
        root = Path(folder).absolute()
        try:
            relative = root.relative_to(vault)
        except ValueError:
            continue
        if len(relative.parts) < 2 or relative.parts[0] != "Projects" or not _clean(relative.parts):
            continue
        roots.append((root, world.get("name") or root.name))
    if resident_home.is_resident(seat) and not alone:
        roots += [(vault / p, "Robin's taste") for p in resident_home.tastes()]
    return [(root, name) for root, name in roots if not read_scope._linked(vault, root) and root.is_dir()]


def _origin(vault, roots, path):
    if not isinstance(path, str) or not path or len(path) > 1000 or "\x00" in path:
        return None
    rel = Path(path)
    if rel.is_absolute() or ".." in rel.parts or not _clean(rel.parts) or rel.suffix.lower() not in KINDS:
        return None
    if rel.as_posix() != path:
        return None
    full = vault / rel
    if read_scope._linked(vault, full):
        return None
    for root, name in roots:
        if full.is_relative_to(root):
            return name
    return None


def origin(studio, viewer, seat, path):
    """Recheck one path against current sharing, open worlds, sight and viewer, without a scan."""
    vault = Path(studio.vault).absolute() if studio.vault else None
    if vault is None:
        return None
    name = _origin(vault, _roots(studio, seat), path)
    return name if name and spatial_base._visible_file(studio, viewer, seat, design=True)(path) else None


def _walk(root, seed):
    """Every file under a folder, in an order set by the seed, never through a link. A None ends each folder, so empty
    ones count in a limited scan too."""
    for here, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted((d for d in dirs if _clean([d]) and not (Path(here) / d).is_symlink()),
                         key=lambda d: sha256((seed + str(Path(here) / d)).encode()).digest())
        for name in sorted(files, key=lambda n: sha256((seed + str(Path(here) / n)).encode()).digest()):
            yield Path(here) / name
        yield None


def feed(studio, viewer, seat, page=0, *, visits=MAX_VISITS):
    """One page of up to 18 paths, the same all day for this agent, mixed across sources and kinds."""
    if type(page) is not int or page < 0 or page >= MAX_VISITS // PAGE or viewer is None:
        return {"items": [], "more": False}
    roots = _roots(studio, seat)
    if not roots:
        return {"items": [], "more": False}
    vault = Path(studio.vault).absolute()
    allowed = spatial_base._visible_file(studio, viewer, seat, design=True)
    seed = str(seat.get("id", "")) + datetime.now(timezone.utc).strftime("%Y-%m-%d")
    pending = deque(_walk(root, seed) for root, _name in roots)
    buckets, seen = {}, set()
    for _ in range(min(visits, MAX_VISITS)):
        if not pending:
            break
        walker = pending.popleft()
        try:
            path = next(walker)
            pending.append(walker)
        except (StopIteration, OSError):
            continue
        if path is None:
            continue
        rel = path.relative_to(vault).as_posix()
        name = _origin(vault, roots, rel)
        if not name or rel in seen or not allowed(rel):
            continue
        seen.add(rel)
        kind = KINDS[path.suffix.lower()]
        buckets.setdefault((name, kind), []).append(rel)
    for key, paths in buckets.items():
        paths.sort(key=lambda p: sha256((seed + p).encode()).digest())
        buckets[key] = deque(paths)
    sources = sorted({name for name, _kind in buckets}, key=lambda n: sha256((seed + n).encode()).digest())
    result = []
    # pictures lead, but every kind gets a turn
    while any(buckets.values()):
        for kind in ("image", "image", "pdf", "note", "movie"):
            for name in sources:
                paths = buckets.get((name, kind))
                if paths:
                    result.append({"path": paths.popleft(), "origin": name})
    start = page * PAGE
    return {"items": result[start:start + PAGE], "more": len(result) > start + PAGE}
