"""Kits: copies the images a Codex or Gemini seat generated into its folder, with the prompt beside each.

Codex: ``~/.codex/generated_images/<thread>/``; the prompts are in the session's rollout.
Gemini (agy): ``~/.gemini/antigravity-cli/brain/<conversation>/``; the prompts are in its image subagent's transcript.
They become ``take-NN.<ext>`` and ``take-NN.md`` in the seat's first write folder, inside its write scope.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path

from core import write_scope

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
MAX_PER_COLLECTION = 12  # images
MAX_BYTES = 25 * 1024 * 1024
TAKE = re.compile(r"^take-(\d{2,3})\.")


def codex_root():
    return Path(os.path.expanduser("~/.codex"))


def gemini_root():
    return Path(os.path.expanduser("~/.gemini/antigravity-cli/brain"))


# -- opening without links -------------------------------------------------------------------------

DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _open_dir(base, parts, *, make=False):
    """A descriptor for ``base``/``parts``, opened one folder at a time with links refused. The caller closes it.
    ``make`` creates the missing folders of ``parts``."""
    fd = os.open("/", DIR_FLAGS)
    try:
        real = Path(os.path.realpath(str(base))).parts[1:]
        for index, part in enumerate(real + tuple(parts)):
            if part in ("", ".", "..") or "/" in part:
                raise OSError("bad path component")
            if make and index >= len(real):
                try:
                    os.mkdir(part, 0o755, dir_fd=fd)
                except FileExistsError:
                    pass
            nxt = os.open(part, DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = nxt
        return fd
    except OSError:
        os.close(fd)
        raise


def _make_dirs(base, parts):
    return _open_dir(base, parts, make=True)


def _open_regular(base, parts):
    """A descriptor for a regular, singly linked file, opened without following links. None when refused."""
    if not parts or any(p in ("", ".", "..") or "/" in p for p in parts):
        return None
    try:
        folder = _open_dir(base, list(parts[:-1]))
    except OSError:
        return None
    try:
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    except OSError:
        return None
    finally:
        os.close(folder)
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        os.close(fd)
        return None
    return fd


def read_regular(vault, rel, limit):
    """At most ``limit`` bytes of a vault file, from the file it opened and checked. None when refused."""
    fd = _open_regular(os.path.realpath(vault), list(Path(rel).parts))
    if fd is None:
        return None
    with os.fdopen(fd, "rb") as handle:
        return handle.read(limit)


def stat_regular(vault, rel):
    """The stat of a vault file, or None when it is missing, linked, hard linked or not a regular file."""
    fd = _open_regular(os.path.realpath(vault), list(Path(rel).parts))
    if fd is None:
        return None
    try:
        return os.fstat(fd)
    finally:
        os.close(fd)


def _read_image(base, parts):
    """An image's bytes, or None. Refuses links, hard links and files over ``MAX_BYTES``."""
    folder = _open_dir(base, parts[:-1])
    try:
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW, dir_fd=folder)
    finally:
        os.close(folder)
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_BYTES:
            return None
        return handle.read()


def _existing_digests(dir_fd, limit=200):
    """SHA-256 of the images already in a folder, so one a seat saved itself is not copied again."""
    found = set()
    for name in sorted(os.listdir(dir_fd))[:limit]:
        if not name.lower().endswith(IMAGE_EXT):
            continue
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dir_fd)
        except OSError:
            continue
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(handle.fileno())
            if stat.S_ISREG(info.st_mode) and info.st_size <= MAX_BYTES:
                found.add(hashlib.sha256(handle.read()).hexdigest())
    return found


def _read_text(base, parts):
    """A text file under ``base``, read without following links; '' when it cannot be read."""
    try:
        folder = _open_dir(base, parts[:-1])
    except OSError:
        return ""
    try:
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW, dir_fd=folder)
    except OSError:
        return ""
    finally:
        os.close(folder)
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            return ""
        return handle.read(MAX_BYTES).decode("utf-8", "replace")


def _no_links(path, base):
    """True when no part of ``path`` from ``base`` down (``base`` included) is a link."""
    path, base = Path(path), Path(base)
    try:
        rel = path.relative_to(base)
    except ValueError:
        return False
    current = base
    for part in (None,) + rel.parts:
        current = current if part is None else current / part
        if current.is_symlink():
            return False
    return True


# -- images a seat made ----------------------------------------------------------------------------

def _images(folder, base):
    """Regular image files directly in ``folder``, oldest first, with no link from ``base`` down."""
    if not _no_links(folder, base) or not Path(folder).is_dir():
        return []
    return sorted((p for p in Path(folder).iterdir()
                   if p.suffix.lower() in IMAGE_EXT and not p.is_symlink() and p.is_file()),
                  key=lambda p: (p.stat().st_mtime, p.name))


def codex_images(thread, *, root=None):
    """[(image, provenance)], oldest first: only files the thread's own rollout records as generated."""
    root = Path(root) if root is not None else codex_root()
    if not _safe_id(thread):
        return []
    found = _images(root / "generated_images" / thread, root)
    prompts = {}
    for rollout in glob.glob(str(root / "sessions" / "*" / "*" / "*" / ("rollout-*-" + thread + ".jsonl"))):
        try:
            parts = list(Path(rollout).relative_to(root).parts)
        except ValueError:
            continue
        for line in _read_text(root, parts).splitlines():
            if "image_gen.generation" not in line:
                continue
            for item in _items(line):
                if item.get("kind") == "image_gen.generation" and item.get("id"):
                    prompts[str(item["id"])] = item.get("revisedPrompt") or item.get("prompt") or ""
    return [(p, {"tool": "Codex image generation", "prompt": prompts[p.stem], "root": root,
                 "parts": ["generated_images", thread, p.name],
                 "source": "~/.codex/generated_images/" + thread + "/" + p.name}) for p in found if p.stem in prompts]


def _safe_id(value):
    return isinstance(value, str) and re.match(r"^[A-Za-z0-9][A-Za-z0-9_-]{3,80}$", value) is not None


def _items(line):
    """Every dict with a ``kind`` in one JSON line; rollout items nest under payload and item."""
    try:
        data = json.loads(line)
    except ValueError:
        return []
    out, stack = [], [data]
    while stack:
        value = stack.pop()
        if isinstance(value, dict):
            if "kind" in value:
                out.append(value)
            stack.extend(v for v in value.values() if isinstance(v, (dict, list)))
        elif isinstance(value, list):
            stack.extend(v for v in value if isinstance(v, (dict, list)))
    return out


SAVED = re.compile(r"Generated image is saved at (\S+?)\.?(?:\s|$)")


def gemini_images(conversation, *, root=None):
    """[(image, provenance)], oldest first: only images its own image subagents record as saved at that path."""
    root = Path(root) if root is not None else gemini_root()
    if not _safe_id(conversation):
        return []
    home = root / conversation
    found = {str(p): p for p in _images(home, root)}
    if not found:
        return []
    subagents = home / ".system_generated" / "subagents"
    records = {}
    for link in (sorted(subagents.iterdir()) if _no_links(subagents, root) and subagents.is_dir() else []):
        sub = link.stem
        transcript = root / sub / ".system_generated" / "logs" / "transcript.jsonl"
        if not (_safe_id(sub) and link.suffix == ".json" and _no_links(transcript, root) and transcript.is_file()):
            continue
        last = None
        for line in _read_text(root, [sub, ".system_generated", "logs", "transcript.jsonl"]).splitlines():
            try:
                step = json.loads(line)
            except ValueError:
                continue
            if not isinstance(step, dict):
                continue
            for call in step.get("tool_calls") or []:
                if isinstance(call, dict) and call.get("name") == "generate_image":
                    last = {k: _unquote(v) for k, v in (call.get("args") or {}).items()}
            match = SAVED.search(str(step.get("content") or ""))
            if match and last is not None:
                records[match.group(1)] = last
    out = []
    for path_text, path in sorted(found.items(), key=lambda item: item[1].stat().st_mtime):
        call = records.get(path_text)
        if call is None:
            continue
        out.append((path, {"tool": "Gemini image-generator (agy)", "prompt": call.get("Prompt"),
                           "aspect_ratio": call.get("AspectRatio"), "image_name": call.get("ImageName"),
                           "root": root, "parts": [conversation, path.name],
                           "source": "~/.gemini/antigravity-cli/brain/" + conversation + "/" + path.name}))
    return out


def _unquote(value):
    """A tool argument as agy stores it: JSON text inside the JSON record."""
    if isinstance(value, str):
        try:
            loaded = json.loads(value)
            return loaded if isinstance(loaded, (str, int, float)) else value
        except ValueError:
            return value
    return value


# -- collecting takes ------------------------------------------------------------------------------

def _write_new(folder_fd, name, data):
    """Create ``name`` in the folder held by ``folder_fd``: never over a file or through a link."""
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=folder_fd)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)


FINDERS = {"codex": codex_images, "gemini": gemini_images}


def pick_named(new, text):
    """(chosen, skipped): the images ``text`` names by file, or by Gemini's image name (its newest).
    When it names none, all are chosen."""
    low = (text or "").lower()

    def named(word):
        return isinstance(word, str) and bool(word.strip()) and \
            re.search(r"(?<![\w.-])" + re.escape(word.strip().lower()) + r"(?![\w-])", low) is not None

    chosen = [item for item in new if named(item[0].name) or named(item[0].stem)]
    newest = {}
    for item in new:
        name = item[1].get("image_name")
        if item not in chosen and named(name):
            newest[name.strip().lower()] = item
    chosen += [item for item in newest.values() if item not in chosen]
    if not chosen:
        return list(new), []
    return [item for item in new if item in chosen], [item for item in new if item not in chosen]


def collect(agent, vault, seen, *, roots=None, named_by=None):
    """Copy the session's images not in ``seen`` into the seat's first write folder. Returns (copied, seen, extras).
    With ``named_by`` only the images that text names are copied; the others are marked seen and returned as extras."""
    finder = FINDERS.get(agent.get("provider"))
    grant = agent.get("grant") or []
    if finder is None or not agent.get("session") or not grant or vault is None:
        return [], list(seen), []
    kwargs = {"root": roots[agent["provider"]]} if roots and agent["provider"] in roots else {}
    new = [(p, meta) for p, meta in finder(agent["session"], **kwargs) if meta["source"] not in seen]
    if not new:
        return [], list(seen), []
    extras = []
    if named_by is not None:
        new, skipped = pick_named(new, named_by)
        extras = [p.name for p, _ in skipped]
        seen = list(seen) + [meta["source"] for _, meta in skipped]
    rel = grant[0]
    folder = Path(vault) / rel
    if write_scope.link_in(vault, rel) is not None:
        return [], list(seen), []
    if not folder.is_dir() or folder.is_symlink():
        return [], list(seen), []
    scope = write_scope.for_grant(vault, grant)
    try:
        target = _open_dir(os.path.realpath(vault), list(Path(rel).parts))
    except OSError:
        return [], list(seen), []
    copied, seen = [], list(seen)
    try:
        number = max([int(m.group(1)) for m in (TAKE.match(n) for n in os.listdir(target)) if m] or [0])
        already = _existing_digests(target)
        for path, meta in new[:MAX_PER_COLLECTION]:
            seen.append(meta["source"])
            try:
                data = _read_image(meta["root"], meta["parts"])
            except OSError:
                data = None
            if data is None:
                continue
            digest = hashlib.sha256(data).hexdigest()
            if digest in already:
                continue
            already.add(digest)
            number += 1
            name = "take-" + str(number).zfill(2)
            image_name, note_name = name + path.suffix.lower(), name + ".md"
            if not (scope.check(str(folder / image_name))[0] and scope.check(str(folder / note_name))[0]):
                continue
            try:
                _write_new(target, image_name, data)
                note = ["# " + name, "", "Collected by TAKAMA from " + agent.get("name", "the seat") + "'s session on "
                    + datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC") + ".", "",
                    "- Tool: " + meta["tool"], "- Seat brand: " + agent["provider"] + (", model " + agent["model"] if agent.get("model") else ""),
                    "- Original file: `" + meta["source"] + "`"]
                if meta.get("aspect_ratio"):
                    note.append("- Aspect ratio: " + str(meta["aspect_ratio"]))
                note += ["", "## Prompt", "", (meta.get("prompt") or "[?] not found in the tool's own records").strip(), ""]
                _write_new(target, note_name, "\n".join(note).encode("utf-8"))
            except OSError:
                continue
            copied += [rel + "/" + image_name, rel + "/" + note_name]
    finally:
        os.close(target)
    return copied, seen[-500:], extras


