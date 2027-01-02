"""Set a project's look from a Kibun Direction: read the Direction, write the project's ``Look.md``.

Only the owner's requests reach this. Kibun is read, never changed; its Directions are in DIRECTIONS, of two kinds:
a note, ``<date> - <title>.md``, and a folder, ``<id>/direction.json`` (made by Kibun's ``scripts/direction_store.py``).
Everything read is flattened to plain sentences, so a Direction can't add headings, links or instructions to ``Look.md``.
"""
from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path

from core import studio_base
from core import write_scope
from work import worlds as worlds_mod

DIRECTIONS = "Projects/Kibun/directions"
LIBRARY_INDEX = "Projects/Kibun/library/index.json"
READINGS = "Projects/Kibun/readings"
IMAGE_TYPES = {"png", "jpg", "jpeg", "webp", "gif"}
MAX_IMAGES = 3
LOOK_MAX = 2500
READ_MAX = 512 * 1024
REFERENCE_FOLDER = "References/kibun"
SOURCE_PREFIX = "Source: Kibun Direction "
_HEX = re.compile(r"#[0-9A-Fa-f]{6}\b")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_ID_OK = re.compile(r"^[^/\\\x00]{1,200}$")


# -- reading ---------------------------------------------------------------------------------------


def _root(vault):
    return Path(os.path.realpath(vault))


def _read(path):
    """A small text file, or "" when it is missing, a link, too big or unreadable."""
    try:
        st = os.lstat(path)
        if not stat.S_ISREG(st.st_mode) or st.st_size > READ_MAX:
            return ""
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _flat(text, limit=None):
    """One line of plain words: no control characters, links or Markdown structure."""
    text = _CONTROL.sub(" ", str(text or ""))
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[`*_]{1,3}", "", text)
    text = " ".join(text.split()).lstrip("#>-+ ")
    return _cut(text, limit) if limit else text


def _cut(text, limit):
    """At most ``limit`` characters, ending at a sentence when one ends in the second half."""
    if len(text) <= limit:
        return text
    head = text[:limit]
    stop = max(head.rfind(". "), head.rfind("; "))
    if stop > limit * 0.5:
        return head[:stop + 1]
    return head.rsplit(" ", 1)[0].rstrip(",;:") + "…"


def _stop(text):
    """The text with a full stop at its end."""
    return text if text[-1:] in ".!?…" else text + "."


def _frontmatter(text):
    meta = {}
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for line in lines[1:]:
            if line.strip() == "---":
                break
            key, colon, value = line.partition(":")
            if colon:
                meta[key.strip()] = value.strip()
    return meta


def _body(text):
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for i, line in enumerate(lines[1:], 1):
            if line.strip() == "---":
                return "\n".join(lines[i + 1:])
    return text


def _sections(body):
    """``{heading: text}`` for the ``##`` sections of a Direction note."""
    out, name, buf = {}, None, []
    for line in body.splitlines():
        if line.startswith("## "):
            if name is not None:
                out[name] = "\n".join(buf)
            name, buf = line[3:].strip().lower(), []
        elif name is not None:
            buf.append(line)
    if name is not None:
        out[name] = "\n".join(buf)
    return out


def _bold(body, label):
    """The paragraph that follows ``**Label.**``, or ""."""
    match = re.search(r"^\*\*" + re.escape(label) + r"\.?\*\*\.?[ \t]*(.*)$", body, re.M | re.I)
    return match.group(1).strip() if match else ""


def _bullets(text):
    return [line[2:].strip() for line in text.splitlines() if line.startswith("- ")]


def _dir_of(vault):
    return _root(vault) / DIRECTIONS


# -- the list --------------------------------------------------------------------------------------


def directions(vault):
    """Every Direction Kibun has, newest first: ``[{id, title, date, kind}]``. ``kind`` is "note" or "folder"."""
    root = _dir_of(vault)
    out = []
    try:
        children = sorted(root.iterdir())
    except OSError:
        return out
    for child in children:
        name = child.name
        if name.startswith(".") or child.is_symlink():
            continue
        if child.is_file() and name.endswith(".md"):
            text = _read(child)
            meta = _frontmatter(text)
            heading = re.search(r"^# (.+)$", _body(text), re.M)
            stem = name[:-3]
            out.append({"id": stem, "title": _flat(heading.group(1) if heading else stem, 120),
                        "date": (meta.get("created") or stem[:10])[:10], "kind": "note"})
        elif child.is_dir() and (child / "direction.json").is_file():
            record = _json(child / "direction.json")
            if record is None:
                continue
            out.append({"id": name, "title": _flat(record.get("name") or name, 120),
                        "date": str(record.get("created") or name[:10])[:10], "kind": "folder"})
    out.sort(key=lambda d: (d["date"], d["title"]), reverse=True)
    return out


def _dict(value):
    return value if isinstance(value, dict) else {}


def _json(path):
    text = _read(path)
    if not text:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _find(vault, direction_id):
    """The listed Direction with this id. The id is matched before it is ever used in a path."""
    if not isinstance(direction_id, str) or not _ID_OK.match(direction_id):
        raise studio_base.ToolError("that is not a Kibun Direction")
    for item in directions(vault):
        if item["id"] == direction_id:
            return item
    raise studio_base.ToolError("Kibun has no Direction called " + _flat(direction_id, 80))


# -- images ----------------------------------------------------------------------------------------


def resolve_image(vault, rel):
    """The vault-relative path of a Direction's image, or None. It must be a plain, visible picture file inside the vault, with
    no link anywhere on the way."""
    if not isinstance(rel, str) or not rel.strip() or "\0" in rel or "\\" in rel:
        return None
    rel = rel.strip().strip("/")
    parts = rel.split("/")
    if any(not p or p.startswith(".") for p in parts):
        return None
    if parts[-1].rsplit(".", 1)[-1].lower() not in IMAGE_TYPES or "." not in parts[-1]:
        return None
    vault_real = _root(vault)
    current = vault_real
    for part in parts:
        current = current / part
        try:
            if stat.S_ISLNK(os.lstat(current).st_mode):
                return None
        except OSError:
            return None
    if not stat.S_ISREG(os.lstat(current).st_mode):
        return None
    try:
        Path(os.path.realpath(current)).relative_to(vault_real)
    except ValueError:
        return None
    return rel


def _usable(vault, rel):
    """``resolve_image``, and also allowed by the copy rule, so every thumbnail offered can be copied."""
    rel = resolve_image(vault, rel)
    if rel is None:
        return None
    try:
        worlds_mod._vault_path(vault, rel, must_exist=True)
    except studio_base.ToolError:
        return None
    return rel


def _library(vault):
    """Image paths by reference id, from Kibun's index."""
    index = _read(_root(vault) / LIBRARY_INDEX)
    try:
        items = json.loads(index) if index else []
    except ValueError:
        items = []
    return {i.get("slug"): i.get("image") for i in items if isinstance(i, dict) and i.get("slug")}


def _reading_image(vault, slug):
    """The ``image:`` a reading note records for this reference, or None."""
    if not isinstance(slug, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,200}", slug):
        return None
    return _frontmatter(_read(_root(vault) / READINGS / (slug + ".md"))).get("image") or None


def _images(vault, wanted):
    """Up to three usable images from ``wanted``, a list of ``("path", rel)`` or ``("slug", slug)``."""
    library, found = None, []
    for kind, value in wanted:
        if kind == "slug":
            if library is None:
                library = _library(vault)
            value = library.get(value) or _reading_image(vault, value)
        rel = _usable(vault, value) if value else None
        if rel and rel not in found:
            found.append(rel)
        if len(found) == MAX_IMAGES:
            break
    return found


# -- writing Look.md -------------------------------------------------------------------------------


def _hexes(text):
    seen = []
    for h in _HEX.findall(text or ""):
        h = h.upper()
        if h not in seen:
            seen.append(h)
    return seen


def _sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def _note_parts(vault, item):
    """The parts of a look, from a Direction note."""
    text = _read(_dir_of(vault) / (item["id"] + ".md"))
    meta, body = _frontmatter(text), _body(text)
    sections = _sections(body)
    direction = _flat(_bold(body, "Direction") or _bold(body, "Vibe"))
    mood = _flat(_bold(body, "Mood"))
    subject = _flat(meta.get("purpose") or _bold(body, "What Robin asked for") or item["title"], 240)
    is_light = lambda s: re.search(r"\blight|\blit\b|shadow|highlight|glow", s, re.I)
    light = " ".join(s for s in _sentences(direction) if is_light(s))
    direction = " ".join(s for s in _sentences(direction) if not is_light(s)) or direction
    palette = _hexes(meta.get("palette", "")) or _hexes(direction)
    avoid = []
    conflicts = [_flat(c, 140) for c in _bullets(sections.get("conflicts", ""))]
    if conflicts:
        avoid.append("Do not mix both sides of these pulls; pick the Direction's side: " + "; ".join(conflicts[:4]) + ".")
    carry = []
    for line in _bullets(sections.get("carryover to watch", "")):
        who, _, rest = line.partition(":")
        first = [p.strip() for p in rest.split(";")[:3] if p.strip()]
        if who.startswith("From ") and first:
            carry.append(_flat(who[5:].strip('" '), 40) + " (" + _flat("; ".join(first), 110).rstrip(";,: ") + ")")
    if carry:
        avoid.append("Do not copy the references' own subjects, wording or objects: " + "; ".join(carry[:4]) + ".")
    ticked = (re.search(r"`([^`]+)`", line) for line in _bullets(sections.get("source images", "")))
    wanted = [("path", match.group(1)) for match in ticked if match]
    wanted += [("slug", slug) for slug in re.findall(r"\]\(\.\./readings/([^)]+)\.md\)", sections.get("what is taken from where", ""))]
    return {"subject": subject, "palette": [(h, "") for h in palette], "mood": mood, "light": _flat(light, 300),
            "direction": _flat(direction, 900), "avoid": avoid, "wanted": wanted}


def _folder_parts(vault, item):
    """The parts of a look, from a Direction's direction.json."""
    record = _json(_dir_of(vault) / item["id"] / "direction.json") or {}
    look, mood, story, light, styling = (_dict(record.get(key)) for key in ("look", "mood", "story", "light", "styling"))
    subject = _flat(record.get("keyDetails"), 240) or _flat(story.get("premise"), 240) or _flat(mood.get("title"), 120) or item["title"]
    palette = []
    for swatch in look.get("palette") or []:
        if isinstance(swatch, dict) and _HEX.fullmatch(str(swatch.get("hex") or "")):
            palette.append((swatch["hex"].upper(), _flat(swatch.get("role"), 30)))
    if not palette:
        palette = [(h, "") for h in _hexes(look.get("text"))]
    mood_text = _flat(" ".join(_stop(_flat(x)) for x in (mood.get("title"), mood.get("intent")) if _flat(x)), 360)
    if not mood_text:
        feelings = (_dict(_dict(node).get("brief")).get("feeling") for node in record.get("outputs") or [])
        mood_text = _flat(next(filter(None, feelings), ""), 100)
    direction = _flat(" ".join(x for x in (look.get("text"), styling.get("text")) if x), 900)
    wanted = [("slug", ref["id"]) for ref in record.get("refs") or [] if isinstance(ref, dict) and ref.get("id")]
    return {"subject": subject, "palette": palette[:10], "mood": mood_text, "light": _flat(light.get("text"), 300),
            "direction": direction, "avoid": [], "wanted": wanted}


def convert(vault, direction_id, *, copied=None):
    """The Direction as Look.md: ``{id, title, date, kind, text, images}``. Writes nothing. ``copied`` names the project's own
    copies as reference images."""
    item = _find(vault, direction_id)
    parts = _note_parts(vault, item) if item["kind"] == "note" else _folder_parts(vault, item)
    images = _images(vault, parts["wanted"])
    lines = ["# Look", "", SOURCE_PREFIX + item["title"] + ", " + item["date"], ""]
    sections = [("Subject", parts["subject"]),
                ("Palette", ", ".join(h + (" (" + role + ")" if role else "") for h, role in parts["palette"])),
                ("Light and mood", " ".join(_stop(x) for x in (parts["mood"], parts["light"]) if x)),
                ("Direction", parts["direction"]),
                ("Avoid", "\n".join("- " + a for a in parts["avoid"]) if parts["avoid"]
                 else "Nothing was recorded to avoid in this Direction.")]
    for heading, value in sections:
        if value:
            lines += ["## " + heading, "", value, ""]
    if copied:
        lines += ["## Reference images", ""] + ["- " + path for path in copied[:MAX_IMAGES]] + [""]
    text = "\n".join(lines).rstrip("\n") + "\n"
    if len(text) > LOOK_MAX:
        text = _cut(text, LOOK_MAX - 1).rstrip() + "\n"
    return {**item, "text": text, "images": images}


def source_line(text):
    """The ``Source:`` line of a Look.md written here, or None."""
    for line in str(text or "").splitlines()[:12]:
        if line.startswith(SOURCE_PREFIX):
            return line[len("Source: "):].strip()
    return None


def current(folder):
    """What a project's Look.md says about itself: ``{exists, source}``."""
    path = Path(folder) / "Look.md"
    try:
        exists = stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        exists = False
    return {"exists": exists, "source": source_line(_read(path)) if exists else None}


# -- the owner's actions ---------------------------------------------------------------------------


def preview(vault, direction_id):
    """The text and candidate images for the dialog. Nothing is written."""
    done = convert(vault, direction_id)
    return {"direction": done["id"], "title": done["title"], "date": done["date"], "text": done["text"],
            "images": [{"path": p, "name": p.rsplit("/", 1)[-1]} for p in done["images"]]}


def _project(studio, vault, world_id):
    """``(folder, record)`` of an open project whose folder is in Projects."""
    if world_id == "desk" or not isinstance(world_id, str):
        raise studio_base.ToolError("pick a project")
    record = studio.store.tables.get("worlds", {}).get(world_id)
    if record is None or not worlds_mod.is_open(record):
        raise studio_base.ToolError("pick an open project")
    rel = worlds_mod._rel(vault, record.get("folder") or "")
    if not rel or "/" not in rel or rel.split("/")[0].casefold() != "projects":
        raise studio_base.ToolError("a look belongs in a project's folder")
    return rel, record


def _free(directory, name):
    """``name``, or ``stem-2.ext``, ``stem-3.ext``: the first not taken in ``directory``."""
    stem, dot, ext = name.rpartition(".")
    candidate, n = name, 1
    while os.path.lexists(directory / candidate):
        n += 1
        candidate = stem + "-" + str(n) + dot + ext
    return candidate


def _safe_name(path):
    name = re.sub(r"[^A-Za-z0-9._ -]+", "-", path.rsplit("/", 1)[-1]).strip(" .-")
    return name or "reference.jpg"


def apply(studio, vault, world_id, direction_id, copy_images=False):
    """Write ``Look.md`` as the owner confirmed it; an existing one is renamed to ``Look-previous.md`` first. Images are copied
    before that, and a copy that fails stops everything with ``Look.md`` untouched."""
    folder_rel, record = _project(studio, vault, world_id)
    candidate = convert(vault, direction_id)
    vault_real = _root(vault)
    target_rel = folder_rel + "/Look.md"
    worlds_mod._vault_path(vault, target_rel, must_exist=False, verb="write", verbs="writes")
    folder = vault_real / folder_rel
    plans, taken = [], set()
    for src in candidate["images"] if copy_images else ():
        name = _free(folder / REFERENCE_FOLDER, _safe_name(src))
        while name in taken:
            name = _free(folder / REFERENCE_FOLDER, "x-" + name)
        taken.add(name)
        plans.append(worlds_mod.copy_plan(studio, vault, src, folder_rel + "/" + REFERENCE_FOLDER + "/" + name))
    done = []
    for plan in plans:
        try:
            worlds_mod.copy_path(studio, vault, plan, by="Robin")
        except studio_base.ToolError as exc:
            raise studio_base.Conflict("Look.md was not written. " + str(exc)
                                      + (" Already copied: " + ", ".join(p["to"] for p in done) + "." if done else ""))
        done.append(plan)
    final = convert(vault, direction_id, copied=[p["to"] for p in done]) if done else candidate
    target = folder / "Look.md"
    previous = None
    if os.path.lexists(target):
        if not stat.S_ISREG(os.lstat(target).st_mode):
            raise studio_base.ToolError("Look.md is not a plain file, so TAKAMA leaves it for you to look at")
        previous = _free(folder, "Look-previous.md")
        os.rename(target, folder / previous)
    write_scope.write_fresh(target, final["text"].encode("utf-8"))
    studio.note("Robin set the look of " + (record.get("name") or world_id) + " from Kibun Direction " + final["title"]
                + (", copied " + str(len(done)) + " reference image" + ("" if len(done) == 1 else "s") if done else ""),
                world=world_id)
    return {"world": world_id, "look": target_rel, "previous": folder_rel + "/" + previous if previous else None,
            "source": source_line(final["text"]), "copied": [p["to"] for p in done]}
