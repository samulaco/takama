"""What agents can draw besides words and files: diagrams with links, slides, charts and small 3D scenes.

Each is data the page knows how to draw, checked here field by field.
"""
from __future__ import annotations

import math
import re

import takama_mcp as mcp
from core.studio_base import ToolError

HEX = re.compile(r"#[0-9a-fA-F]{6}")
FAR = 50.0  # limit of a place or a size in a scene


def _need(ok, message):
    if not ok:
        raise ToolError(message)


def _list(value, low, high, name):
    _need(isinstance(value, list) and low <= len(value) <= high, f"Give {low} to {high} {name}")
    return value


def _only(item, keys, name):
    _need(isinstance(item, dict) and item.keys() <= set(keys), name + " takes " + ", ".join(keys))


def _words(value, limit, name):
    _need(isinstance(value, str) and len(value) <= limit, f"Keep {name} under {limit} characters")


def _number(value, low, high, name):
    _need(type(value) in (int, float) and math.isfinite(value), name + " is a number")
    return max(low, min(high, value))


def _color(value):
    _need(isinstance(value, str) and HEX.fullmatch(value), "Give a #rrggbb color")


def item(value):
    """An item of a diagram with a kind, which gives it its shape and color on the page."""
    _only(value, ("title", "line", "kind"), "An item")
    _need(isinstance(value.get("title"), str) and value["title"].strip(), "Give each item a title")
    _words(value["title"], 120, "an item's title")
    _words(value.get("line", ""), 200, "the line under it")
    _need(value.get("kind", "step") in mcp.DIAGRAM_KINDS, "An item is " + ", ".join(mcp.DIAGRAM_KINDS))


def links(n):
    count = len(n["items"])
    out = []
    for link in _list(n["links"], 1, 40, "links"):
        _only(link, ("from", "to", "text"), "A link")
        _need(all(type(link.get(k)) is int and 0 <= link[k] < count for k in ("from", "to")) and link["from"] != link["to"],
              "A link goes from one item to another, counted from 0")
        _words(link.get("text", ""), 60, "a link's words")
        out.append(dict(link))
    return out


def slides(n, file_ok):
    for slide in _list(n["slides"], 1, 30, "slides"):
        _only(slide, ("title", "text", "path"), "A slide")
        _need(any(slide.get(k) for k in ("title", "text", "path")), "Each slide shows something")
        _words(slide.get("title", ""), 140, "a slide's title")
        _words(slide.get("text", ""), 1200, "a slide's words")
        _need("path" not in slide or file_ok(slide["path"]), "Choose a visible file within your scope")
    return n["slides"]


def chart(n):
    c = n["chart"]
    _only(c, ("type", "labels", "series", "unit"), "A chart")
    _need(c.get("type") in mcp.SPACE_CHARTS, "A chart is " + ", ".join(mcp.SPACE_CHARTS))
    labels = _list(c.get("labels"), 1, 60, "labels")
    for item in labels:
        _words(item, 60, "a label")
    _words(c.get("unit", ""), 12, "the unit")
    for line in _list(c.get("series"), 1, 5, "series"):
        _only(line, ("name", "values", "color"), "A series")
        _words(line.get("name", ""), 60, "a series name")
        _need(isinstance(line.get("values"), list) and len(line["values"]) == len(labels), "Each series has one value per label")
        for v in line["values"]:
            _number(v, -1e15, 1e15, "A value")
        if "color" in line:
            _color(line["color"])
    return c


def scene(n):
    s = n["scene"]
    _only(s, ("objects",), "A scene")
    out = []
    for o in _list(s.get("objects"), 1, 120, "objects"):
        _only(o, ("shape", "at", "size", "turn", "color", "name"), "An object in a scene")
        _need(o.get("shape") in mcp.SPACE_SOLIDS, "Shapes are " + ", ".join(mcp.SPACE_SOLIDS))
        item = {"shape": o["shape"]}
        for key, low, high, normal in (("at", -FAR, FAR, [0, 0, 0]), ("size", .01, FAR, [1, 1, 1]), ("turn", -360, 360, None)):
            value = o.get(key, normal)
            if value is None:
                continue
            item[key] = [_number(v, low, high, key) for v in _list(value, 3, 3, "numbers for " + key)]
        if "color" in o:
            _color(o["color"])
            item["color"] = o["color"]
        if "name" in o:
            _words(o["name"], 60, "a name")
            item["name"] = o["name"]
        out.append(item)
    return {"objects": out}


def check(n, file_ok):
    """The checked form of the one field that makes this object what it is."""
    if "links" in n:
        return {"links": links(n)}
    kind = n["kind"]
    return {kind: slides(n, file_ok) if kind == "slides" else chart(n) if kind == "chart" else scene(n)}
