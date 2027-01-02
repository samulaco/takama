"""The owner edits a picture in Aki; every save is a new version beside the original.

The page does the pixel work and sends the finished PNG, JPEG or WebP. This module checks that the bytes are a picture.
"""
from __future__ import annotations

import base64
import binascii

from work import annotations as annotations_mod
from work import versions
from work import viewer as viewer_mod
from core.studio_base import ToolError

MAX_BODY = 60 * 1024 * 1024   # bytes in one request: base64 of up to 40 MB
MAX_FILE = 40 * 1024 * 1024   # bytes of a picture
KINDS = (".png", ".jpg", ".jpeg", ".webp")
TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


def sniff(data):
    """The real kind of a picture from its first bytes: ``.png``, ``.jpg``, ``.webp``, or None."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def read(studio, viewer, path):
    """``{path, hash, type, data}``: the picture as it is now, in base64."""
    if viewer is None:
        raise ToolError("pictures need a vault")
    try:
        full = viewer.resolve(path if isinstance(path, str) else "")
    except viewer_mod.ViewerError as exc:
        raise ToolError(str(exc))
    if full.suffix.lower() not in KINDS:
        raise ToolError("This is not a picture that can be edited here.")
    if full.stat().st_size > MAX_FILE:
        raise ToolError("This picture is too large to edit here (40 MB at most).")
    data = full.read_bytes()
    return {"path": viewer.rel(full), "hash": annotations_mod.hash_of(data), "type": TYPES[full.suffix.lower()],
            "data": base64.b64encode(data).decode("ascii")}


def save(studio, viewer, body):
    """``{path, hash, data}`` -> ``{path, from, hash}`` of the new version."""
    if not isinstance(body, dict) or set(body) != {"path", "hash", "data"} or not all(isinstance(v, str) for v in body.values()):
        raise ToolError("give path, hash and data")
    if len(body["data"]) > MAX_FILE * 4 // 3 + 8:
        raise ToolError("This picture is too large to save here (40 MB at most).")
    try:
        data = base64.b64decode(body["data"], validate=True)
    except (binascii.Error, ValueError):
        raise ToolError("the picture data is not valid")
    if not data or len(data) > MAX_FILE:
        raise ToolError("This picture is too large to save here (40 MB at most).")
    kind = sniff(data)
    if kind is None:
        raise ToolError("that is not a PNG, JPEG or WebP picture")
    return versions.keep(studio, viewer, body["path"], body["hash"], KINDS, lambda full: data,
                         suffix=_ending(body["path"], kind), family=KINDS)


def _ending(path, kind):
    """The new version's ending when the bytes don't match the original's (a JPEG that gained transparency is a PNG), else
    None."""
    own = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
    return None if own == kind or (own, kind) == (".jpeg", ".jpg") else kind
