"""What every shared table checks the same way: who is calling, plain values, text, files they may see, and drawn pieces."""
from __future__ import annotations

import math
import re
from pathlib import Path

from studio import launch
from agents import read_scope
from agents import resident_home
from tables import shapes
import takama_mcp as mcp
from work import viewer as viewer_mod
from core.coordination_store import canonical
from core.studio_base import ToolError

HEX = shapes.HEX
RESERVED = ("__proto__", "prototype", "constructor")


def _require(ok, message):
    if not ok:
        raise ToolError(message)


def _plain(value, depth=0):
    """Refuse reserved keys, deep nesting and numbers the page can't hold."""
    _require(depth <= 18, "Canvas metadata is nested too deeply")
    if isinstance(value, dict):
        for key, item in value.items():
            _require(key not in RESERVED, "Reserved key in canvas data")
            _plain(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _plain(item, depth + 1)
    elif isinstance(value, float):
        _require(math.isfinite(value), "Canvas numbers must be finite")
    elif type(value) is int:
        _require(abs(value) < 2 ** 53, "Canvas number is outside the safe range")


def _validate(data, limit):
    _plain(data)
    try:
        _require(len(canonical(data)) <= limit, "Too much data to save")
    except (UnicodeError, TypeError, ValueError):
        raise ToolError("Use valid UTF-8 JSON")


def _text(value, limit, field, *, optional=False):
    _require(isinstance(value, str) and len(value) <= limit and (optional or value.strip()),
             f"Give {field} as text up to {limit} characters")


def _world(t, world):
    _require(isinstance(world, str) and world, "Choose a world")
    if world != "desk":
        record = t.get("worlds", {}).get(world)
        _require(record and not record.get("closed"), "World missing or closed")


def _visible_file(studio, viewer, seat, *, folder_ok=False, design=False):
    """A test for a path, under both the owner's viewer restrictions and this seat's launch boundary."""
    if viewer is None or studio.vault is None:
        return lambda path: False
    folder = studio.store.tables.get("worlds", {}).get(seat["world"], {}).get("folder")
    also, alone = resident_home.sights(studio, seat), resident_home.alone(seat)
    sight = read_scope.for_agent(studio.vault, seat["role"], folder, unseen=launch.unseen_for(studio, seat["id"]), also=also,
                                 alone=alone)
    project = Path(folder).resolve() if folder else None
    design_root = sight.vault / "Areas/Design System"
    shared_design = design and "Areas/Design System" in read_scope.load()[1] and design_root in sight.folders

    def allowed(path):
        if not isinstance(path, str) or not path or len(path) > 1000 or "\x00" in path:
            return False
        full = sight.vault / path
        if full.as_posix() != str(sight.vault) + "/" + path or any(part.startswith(".") for part in path.split("/")):
            return False
        if not sight.whole:
            project_file = project and full.is_relative_to(project) and any(full.is_relative_to(f) for f in sight.folders)
            around = also and any(full.is_relative_to(f) for f in sight.folders)
            if not project_file and not around and not (shared_design and full.is_relative_to(design_root)):
                return False
        if any(read_scope._inside(full, private) for private in sight.private):
            return False
        if re.search(r"(?:^|/)TAKAMA/(?:threads|held)/", path, re.I):
            return False
        try:
            return viewer.resolve(path, folder=folder_ok) == full
        except (viewer_mod.ViewerError, ValueError, OSError):
            return False

    return allowed


def _numbers(value, name, ranges):
    _require(isinstance(value, dict) and value and value.keys() <= ranges.keys(),
             name + " takes " + ", ".join(ranges))
    for k, v in value.items():
        _require(type(v) in (int, float) and math.isfinite(v), name + " values are numbers")
    return {k: max(ranges[k][0], min(ranges[k][1], v)) for k, v in value.items()}


def _controls(controls, targets):
    """A panel's controls, checked and completed: the page draws them as they are stored."""
    _require(isinstance(controls, list) and 1 <= len(controls) <= 12, "A panel has 1 to 12 controls")
    ranges = {**mcp.SPACE_LOOK, **mcp.SPACE_LAYOUT}
    out, values = [], {}
    for i, c in enumerate(controls):
        _require(isinstance(c, dict) and c.keys() <= mcp.SPACE_CONTROL["properties"].keys(), "Use only supported control fields")
        kind, prop = c.get("type"), c.get("prop")
        _require(kind in mcp.SPACE_CONTROLS, "Unsupported control")
        _text(c.get("label"), 60, "label")
        key = c.get("id", "c" + str(i + 1))
        _text(key, 40, "control id")
        _require(key not in values and key not in RESERVED, "Give each control its own id")
        _text(c.get("unit", ""), 12, "unit", optional=True)
        item = {**c, "id": key, "targets": _ids(c.get("targets", targets))}
        item.pop("value", None)
        value = c.get("value")
        if kind == "slider":
            low, high = ranges.get(prop, (-1e6, 1e6))
            _require(prop is None or prop in ranges, "A slider changes a numeric prop")
            for k, d in (("min", low if prop else 0), ("max", high if prop else 100)):
                v = c.get(k, d)
                _require(type(v) in (int, float), "min and max are numbers")
                item[k] = max(low, min(high, v))
            _require(item["min"] < item["max"], "min must be below max")
            step = c.get("step", (item["max"] - item["min"]) / 100)
            _require(type(step) in (int, float) and step > 0, "step is a positive number")
            item["step"] = step
            neutral = {"brightness": 1, "contrast": 1, "saturation": 1, "opacity": 1, "zoom": 1, "weight": 400}.get(prop, 0)
            value = neutral if value is None else value
            _require(type(value) in (int, float), "A slider starts at a number")
            value = max(item["min"], min(item["max"], value))
        elif kind == "choice":
            options = c.get("options")
            _require(isinstance(options, list) and 2 <= len(options) <= 8, "A choice has 2 to 8 options")
            labels = []
            item["options"] = []
            for o in options:
                _require(isinstance(o, dict) and o.keys() <= {"label", "set"}, "An option has a label and may set props")
                _text(o.get("label"), 60, "label")
                labels.append(o["label"])
                item["options"].append({"label": o["label"], **({"set": _numbers(o["set"], "set", ranges)} if o.get("set") else {})})
            _require(len(set(labels)) == len(labels), "Give each option its own label")
            _require(value is None or value in labels, "A choice starts at one of its options")
        elif kind == "toggle":
            _require(value is None or type(value) is bool, "A toggle starts true or false")
            value = bool(value)
            if "set" in c:
                item["set"] = _numbers(c["set"], "set", ranges)
        elif kind == "color":
            _require(prop in (None, "color") and (value is None or isinstance(value, str) and HEX.fullmatch(value)),
                     "A color control starts at #rrggbb")
            value = value or "#b8dcfc"
        else:
            _require(prop in (None, "text"), "A text control changes text")
            value = value or ""
            _text(value, 400, "value", optional=True)
        out.append(item)
        values[key] = value
    return out, values


def _ids(value):
    value = [] if value is None else value
    _require(isinstance(value, list) and len(value) <= 40 and all(isinstance(i, str) and 0 < len(i) <= 160 for i in value),
             "targets are object ids")
    return value


def _drawn(n, file_ok, kinds=mcp.SPACE_KINDS):
    """One object an agent draws, checked and completed. ``file_ok`` says whether it may show a file."""
    kind = n.get("kind")
    _require(kind in kinds, "Unsupported node kind")
    for k in ("title", "text", "color", "path"):
        if k in n:
            _text(n[k], 4000 if k == "text" else 1000, k, optional=True)
    if "color" in n:
        _require(HEX.fullmatch(n["color"]), "Give a #rrggbb color")
    if kind == "file":
        _require(file_ok(n.get("path")), "Choose a visible file within your scope")
    else:
        _require("path" not in n, "Only files may carry paths")
    if kind in ("diagram", "palette", "compare", "poll"):
        items = n.get("items")
        _require(isinstance(items, list) and 2 <= len(items) <= 16, "Give 2 to 16 items")
        for item in items:
            if kind == "diagram" and isinstance(item, dict):
                shapes.item(item)
                continue
            _text(item, 400, "item")
            if kind == "palette":
                _require(HEX.fullmatch(item), "Give #rrggbb palette colors")
    else:
        _require("items" not in n, "This node kind does not use items")
        if kind not in ("file", "panel", "rect", "ellipse", *mcp.SPACE_SHAPES):
            _text(n.get("text"), 4000, "text")
    for k in mcp.SPACE_SHAPES:
        _require((k in n) == (kind == k or k == "links" and kind == "diagram" and k in n), k + " belongs to a " + ("diagram" if k == "links" else k))
    if kind in mcp.SPACE_SHAPES or "links" in n:
        n = {**n, **shapes.check(n, file_ok)}
    if "look" in n:
        n = {**n, "look": _numbers(n["look"], "look", mcp.SPACE_LOOK)}
    if kind == "panel":
        _text(n.get("title"), 80, "title")
        targets = _ids(n.get("targets"))
        controls, values = _controls(n.get("controls"), targets)
        n = {**n, "targets": targets, "controls": controls, "values": values}
    else:
        _require("controls" not in n and "targets" not in n, "Only a panel has controls")
    return n


def _seat(studio, agent_id):
    """The calling agent, awake, and the world it works in: the desk for Main."""
    seat = studio.agent(agent_id)
    _require(not (seat.get("retired") or seat.get("stopped")), "Seat inactive")
    world = "desk" if seat["role"] == "main" else seat.get("world")
    _require(world != "desk" or seat["role"] == "main", "Only Main can access the desk")
    _world(studio.store.tables, world)
    return seat, world
