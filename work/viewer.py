"""The viewer: read-only access to vault files for the owner's page.

The page fetches Markdown and plain text over the owner's API (``text``) and escapes it. Everything else comes from a
second loopback port (``serve``) at ``/v/<key>/<file>``: a key is random, short-lived and good for one file's folder.
Only visible files inside the vault are shown, never the folders ``write_scope`` protects. HTML and SVG are cleaned and
sandboxed, with no network, and scripts only when the owner turns them on for that file. While the owner puts notes on a page,
one script of TAKAMA's own runs in it (``page_notes``).
"""
from __future__ import annotations

import html
import os
import posixpath
import re
import secrets
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree

from core import write_scope
from work import media_preview
from work import page_notes

KEY_TTL = 30 * 60
TEXT_MAX = 2 * 1024 * 1024
LIST_MAX = 400
LINK_CACHE = 60.0
SMALL_KEPT = 600     # small copies held in memory, about 40 KB each
SMALL_AT_ONCE = 4    # made at the same time
KINDS = {
    "html": {"html", "htm"},
    "markdown": {"md", "markdown"},
    "text": {"txt", "csv", "json", "yaml", "yml", "py", "js", "css", "toml", "log", "srt", "vtt"},
    "image": {"png", "jpg", "jpeg", "gif", "webp", "svg", "avif", "bmp"},
    "video": {"mp4", "mov", "m4v", "webm"},
    "audio": {"mp3", "wav", "m4a", "aac", "ogg", "flac"},
    "pdf": {"pdf"},
    "word": {"docx"},
    "model": {"glb", "gltf"},
}
KIND_OF = {ext: kind for kind, exts in KINDS.items() for ext in exts}
# What the project wall shows
WALL_KINDS = {"image", "video", "audio", "pdf", "html", "model", "markdown"}
WALL_SKIP_DIRS = {"takama", "code", "src", "node_modules", "__pycache__", "venv", "vendor", "dist", "build", "test", "tests"}
WALL_SKIP_NOTES = {"readme", "handoff", "handoff-archive", "agents", "claude", "look", "look-previous", "license",
                   "references"}
WALL_VERSION = re.compile(r"[ ._-]*\bv\d{1,3}$|_v\d{1,3}$", re.I)  # poster-v3, but not shot_01 and shot_02
WALL_DEPTH = 6
WALL_MAX_FILES = 20000
MIME = {"html": "text/html; charset=utf-8", "htm": "text/html; charset=utf-8", "css": "text/css; charset=utf-8",
        "js": "application/javascript; charset=utf-8", "json": "application/json", "txt": "text/plain; charset=utf-8",
        "csv": "text/plain; charset=utf-8", "md": "text/plain; charset=utf-8", "png": "image/png",
        "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp",
        "svg": "image/svg+xml", "avif": "image/avif", "bmp": "image/bmp", "mp4": "video/mp4",
        "mov": "video/quicktime", "m4v": "video/mp4", "webm": "video/webm", "mp3": "audio/mpeg",
        "wav": "audio/wav", "m4a": "audio/mp4", "aac": "audio/aac", "ogg": "audio/ogg", "flac": "audio/flac",
        "pdf": "application/pdf", "woff": "font/woff", "woff2": "font/woff2", "ttf": "font/ttf", "otf": "font/otf",
        "glb": "model/gltf-binary", "gltf": "model/gltf+json", "vtt": "text/vtt; charset=utf-8"}
VERSION_NUMBER = re.compile(r"[\s._-]*\d{1,3}$")
VERSION_WORD = re.compile(r"(?<=[^\s._-])[\s._-]*[\s._-](?:v|take|draft|ver)$|(?<=[^\s._-])[\s._-]*v$", re.I)


class ViewerError(Exception):
    """A file the viewer won't open; the owner reads the message."""


def kind_of(name):
    return KIND_OF.get(name.rsplit(".", 1)[-1].lower() if "." in name else "", "other")


def version_stem(name):
    """``poster-v3.png`` and ``poster 2.png`` share the stem ``poster``: versions of one thing."""
    stem = name.rsplit(".", 1)[0] if "." in name else name
    bare = VERSION_WORD.sub("", VERSION_NUMBER.sub("", stem)).strip(" ._-")
    return (bare or stem).lower()


def _iso(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat()


class Viewer:
    def __init__(self, vault, *, host_dir=write_scope.HOST, clock=time.time, main_port=None):
        self.vault = Path(os.path.realpath(vault))
        self.scope = write_scope.WriteScope(self.vault, [], host=host_dir)
        self.clock = clock
        self.main_port = main_port      # the only page that may frame files
        self.port = None                # set by serve()
        self.keys = {}                  # key -> {root, expires, scripts, notes}
        self.lock = threading.Lock()
        self._links = (0.0, {})         # (built at, {lower name: [vault paths]})
        self._small = OrderedDict()     # (path, changed, size) -> bytes, or None when none can be made
        self._making = threading.Semaphore(SMALL_AT_ONCE)

    # -- paths -------------------------------------------------------------------------------------

    def resolve(self, rel, *, folder=False):
        """The real path of a vault-relative file or folder. Refuses anything the viewer may not show."""
        if not isinstance(rel, str) or len(rel) > 1000 or "\0" in rel or "\\" in rel:
            raise ViewerError("give a vault-relative path")
        rel = rel.strip().strip("/")
        if rel.startswith("~"):
            raise ViewerError("give a vault-relative path")
        normalized = posixpath.normpath(rel) if rel else ""
        if normalized == ".":
            normalized = ""
        if normalized.startswith("..") or any(part.startswith(".") for part in normalized.split("/") if part):
            raise ViewerError("TAKAMA doesn't open hidden files or paths outside the vault")
        full = Path(os.path.realpath(self.vault / normalized)) if normalized else self.vault
        try:
            inside = full.relative_to(self.vault).as_posix()
        except ValueError:
            raise ViewerError("that path leads outside the vault")
        if inside != "." and self.scope.tier(full) is not None:
            raise ViewerError("TAKAMA doesn't open files in protected or tool folders")
        if folder:
            if not full.is_dir():
                raise ViewerError("no such folder: " + (normalized or "the vault"))
        elif not full.is_file():
            raise ViewerError("no such file: " + normalized)
        return full

    def rel(self, full):
        return Path(full).relative_to(self.vault).as_posix()

    def _walkable(self, here, name):
        """Whether a walk may enter this subfolder: visible, no link, not protected."""
        return not name.startswith(".") and not (here / name).is_symlink() and self.scope.tier(here / name) is None

    # -- files and versions ------------------------------------------------------------------------

    def info(self, rel):
        full = self.resolve(rel)
        st = full.stat()
        name = full.name
        return {"path": self.rel(full), "name": name, "kind": kind_of(name), "bytes": st.st_size,
                "modified": _iso(st.st_mtime), "folder": self.rel(full.parent) if full.parent != self.vault else "",
                "versions": self.versions(full)}

    def take_group(self, rel):
        """``{group, versions, newest}`` for a file, by the same rule as ``versions``."""
        full = self.resolve(rel)
        versions = self.versions(full) or [self.rel(full)]
        key = self.rel(full.parent) + "|" + version_stem(full.name) + "|" + kind_of(full.name)
        return {"group": key, "versions": versions, "newest": versions[-1]}

    def versions(self, full):
        """Sibling files of the same kind and stem, oldest first; empty when there is only one."""
        full = Path(full)
        stem, kind = version_stem(full.name), kind_of(full.name)
        out = []
        try:
            for child in full.parent.iterdir():
                if child.name.startswith(".") or child.is_symlink() or not child.is_file():
                    continue
                if kind_of(child.name) == kind and version_stem(child.name) == stem:
                    out.append((child.stat().st_mtime, self.rel(child)))
        except OSError:
            return []
        return [path for _, path in sorted(out)] if len(out) > 1 else []

    # -- folders and the wall ----------------------------------------------------------------------

    def listing(self, rel):
        """One folder's subfolders, then its files newest first, without what the viewer won't show."""
        full = self.resolve(rel, folder=True)
        entries = []
        for child in full.iterdir():
            if child.name.startswith(".") or child.is_symlink():
                continue
            if self.scope.tier(Path(os.path.realpath(child))) is not None:
                continue
            try:
                st = child.stat()
            except OSError:
                continue
            directory = child.is_dir()
            entries.append({"name": child.name, "path": self.rel(child), "dir": directory,
                            "kind": "folder" if directory else kind_of(child.name),
                            "bytes": None if directory else st.st_size, "modified": _iso(st.st_mtime)})
        folders = sorted((e for e in entries if e["dir"]), key=lambda e: e["name"].lower())
        files = sorted((e for e in entries if not e["dir"]), key=lambda e: e["modified"], reverse=True)
        return {"path": self.rel(full) if full != self.vault else "", "entries": (folders + files)[:LIST_MAX],
                "more": max(0, len(entries) - LIST_MAX)}

    def recent(self, rel, *, limit=12, kinds=None, depth=4):
        """The newest files under a folder."""
        try:
            base = self.resolve(rel, folder=True)
        except ViewerError:
            return []
        found = []
        for root, dirs, files in os.walk(base):
            here = Path(root)
            if len(here.relative_to(base).parts) >= depth:
                dirs[:] = []
            dirs[:] = [d for d in dirs if self._walkable(here, d)]
            for name in files:
                if name.startswith(".") or (kinds and kind_of(name) not in kinds):
                    continue
                path = here / name
                if path.is_symlink():
                    continue
                try:
                    found.append((path.stat().st_mtime, path))
                except OSError:
                    continue
        found.sort(reverse=True)
        return [{"path": self.rel(p), "name": p.name, "kind": kind_of(p.name), "modified": _iso(m)}
                for m, p in found[:limit]]

    def reviewable(self, rel, *, limit=60):
        """What the owner can look at and judge in a project folder, newest first, one per set of versions. Left out: code,
        TAKAMA's files, sub-projects, working notes, and a picture's prompt or first version. ``partial``: too big to walk whole."""
        try:
            base = self.resolve(rel, folder=True)
        except ViewerError:
            return {"items": [], "total": 0, "partial": False}
        groups, looked, partial = {}, 0, False
        for root, dirs, files in os.walk(base):
            here = Path(root)
            depth = len(here.relative_to(base).parts)
            dirs[:] = sorted(d for d in dirs if depth < WALL_DEPTH and d.lower() not in WALL_SKIP_DIRS and self._walkable(here, d)
                             and (d.lower() in WALL_SKIP_NOTES or not (here / d / (d + ".md")).is_file()))
            media = {n.rsplit(".", 1)[0].lower() for n in files if kind_of(n) in ("image", "video", "audio")}
            for name in files:
                looked += 1
                kind = kind_of(name)
                if name.startswith(".") or kind not in WALL_KINDS:
                    continue
                stem = name.rsplit(".", 1)[0].lower()
                if stem.endswith("-original") and stem[:-len("-original")] in media:
                    continue
                if kind == "markdown" and (stem in WALL_SKIP_NOTES or stem in media or (depth == 0 and stem == base.name.lower())):
                    continue
                path = here / name
                if path.is_symlink():
                    continue
                try:
                    stamp = path.stat().st_mtime
                except OSError:
                    continue
                key = self.rel(here) + "|" + (WALL_VERSION.sub("", stem) or stem) + "|" + kind
                group = groups.setdefault(key, {"stamp": -1.0, "path": None, "versions": 0})
                group["versions"] += 1
                if stamp > group["stamp"]:
                    group["stamp"], group["path"] = stamp, path
            if looked > WALL_MAX_FILES:
                partial = True
                break
        newest = sorted(groups.items(), key=lambda g: (g[1]["stamp"], g[0]), reverse=True)
        return {"total": len(newest), "partial": partial, "items": [
            {"path": self.rel(g["path"]), "name": g["path"].name, "kind": kind_of(g["path"].name), "group": key,
             "versions": g["versions"], "modified": _iso(g["stamp"])} for key, g in newest[:limit]]}

    def text(self, rel):
        full = self.resolve(rel)
        if kind_of(full.name) not in ("markdown", "text"):
            raise ViewerError("only Markdown and text files are read as text")
        if full.stat().st_size > TEXT_MAX:
            raise ViewerError("this file is too large to show as text")
        return {**self.info(rel), "text": full.read_text(encoding="utf-8", errors="replace")}

    # -- wikilinks ---------------------------------------------------------------------------------

    def resolve_link(self, target, near=None):
        """The path behind an Obsidian link: ``Name``, ``Folder/Name``, ``Name#Heading`` or ``Name|alias``."""
        if not isinstance(target, str) or not target.strip() or len(target) > 300:
            raise ViewerError("give a link to resolve")
        name = target.split("|", 1)[0].split("#", 1)[0].strip()
        if not name:
            raise ViewerError("that link points inside the same note")
        direct = name if "." in name.rsplit("/", 1)[-1] else name + ".md"
        for attempt in ([posixpath.join(near, direct)] if near else []) + [direct]:
            try:
                return self.rel(self.resolve(attempt))
            except ViewerError:
                continue
        direct = direct.lower()
        candidates = [p for p in self._link_index().get(posixpath.basename(direct), []) if p.lower().endswith(direct)]
        if not candidates:
            raise ViewerError("no note called " + name)
        return min(candidates, key=lambda p: (not p.startswith(near + "/") if near else False, len(p)))

    def _link_index(self):
        """Every visible vault file by lower-case name, rebuilt at most once in LINK_CACHE seconds."""
        built, index = self._links
        if self.clock() - built < LINK_CACHE and index:
            return index
        index = {}
        for root, dirs, files in os.walk(self.vault):
            here = Path(root)
            dirs[:] = [d for d in dirs if self._walkable(here, d)]
            for name in files:
                if not name.startswith("."):
                    index.setdefault(name.lower(), []).append(self.rel(here / name))
        self._links = (self.clock(), index)
        return index

    # -- keys --------------------------------------------------------------------------------------

    def issue(self, rel, *, scripts=False, notes=False):
        """A short-lived key for one file's folder, and the URL path of the file under it. ``notes``: a page tells where it is
        scrolled, for the owner's notes."""
        full = self.resolve(rel)
        if not isinstance(scripts, bool) or not isinstance(notes, bool):
            raise ViewerError("scripts and notes must be true or false")
        key = "vk_" + secrets.token_urlsafe(24)
        now = self.clock()
        with self.lock:
            for old in [k for k, v in self.keys.items() if v["expires"] < now]:
                del self.keys[old]
            self.keys[key] = {"root": full.parent, "expires": now + KEY_TTL, "scripts": scripts, "notes": notes}
        return {**self.info(rel), "key": key, "url": "/v/" + key + "/" + quote(full.name),
                "expires_in": KEY_TTL, "scripts": scripts, "port": self.port}

    def lookup(self, key, sub):
        """``(file, grant)`` for a viewer URL, or ``(None, None)``: unknown or expired key, or outside its folder."""
        with self.lock:
            grant = self.keys.get(key)
        if grant is None or grant["expires"] < self.clock():
            return None, None
        if not sub or "\0" in sub or "\\" in sub:
            return None, None
        normalized = posixpath.normpath(sub)
        if normalized.startswith("..") or normalized.startswith("/") or \
                any(part.startswith(".") for part in normalized.split("/")):
            return None, None
        full = Path(os.path.realpath(grant["root"] / normalized))
        try:
            full.relative_to(grant["root"])
            full.relative_to(self.vault)
        except ValueError:
            return None, None
        if self.scope.tier(full) is not None or not full.is_file():
            return None, None
        return full, grant

    def small(self, full):
        """A small copy of a picture or a video's first look, kept until the file changes. None when it can't be made
        here: without ffmpeg, or for a kind it doesn't read."""
        stat = full.stat()
        key = (str(full), stat.st_mtime_ns, stat.st_size)
        with self.lock:
            if key in self._small:
                self._small.move_to_end(key)
                return self._small[key]
        with self._making:
            try:
                data = media_preview.small(full) or None
            except (RuntimeError, ValueError):
                data = None
        with self.lock:
            self._small[key] = data
            while len(self._small) > SMALL_KEPT:
                self._small.popitem(last=False)
        return data

    # -- the second port ---------------------------------------------------------------------------

    def frame_ancestors(self):
        port = str(self.main_port) if self.main_port else "*"
        return "http://127.0.0.1:" + port + " http://localhost:" + port

    def csp(self, scripts, key, nonce=None):
        """The content policy of a sandboxed page: assets only from its own key's folder. ``'self'`` matches nothing in a sandbox.
        ``nonce`` lets in the one script of TAKAMA's own."""
        here = " ".join("http://" + host + ":" + str(self.port) + "/v/" + key + "/" for host in ("127.0.0.1", "localhost"))
        sandbox = "sandbox allow-scripts" if scripts or nonce else "sandbox"
        script = ("script-src " + here + " 'unsafe-inline'" if scripts else "script-src 'nonce-" + nonce + "'" if nonce
                  else "script-src 'none'")
        return ("default-src 'none'; " + sandbox + "; " + script + "; img-src " + here + " data: blob:; media-src " + here
                + "; style-src " + here + " 'unsafe-inline'; font-src " + here + " data:; connect-src 'none'; "
                "form-action 'none'; base-uri 'none'; frame-src 'none'; worker-src 'none'; manifest-src 'none'; "
                "frame-ancestors " + self.frame_ancestors())

    def serve(self, port=0):
        server = ThreadingHTTPServer(("127.0.0.1", port), type("Handler", (Requests,), {"viewer": self}))
        server.daemon_threads = True
        self.port = server.server_address[1]
        return server


# -- one request to that port ----------------------------------------------------------------------

class Requests(BaseHTTPRequestHandler):
    """One request to the viewer's port, which only reads and checks the Host header. ``viewer`` is set by ``Viewer.serve``."""

    viewer = None
    server_version = "TAKAMA-viewer/1"

    def log_message(self, *args):
        return

    def _host_ok(self):
        port = str(self.server.server_address[1])
        return self.headers.get("Host", "") in ("127.0.0.1:" + port, "localhost:" + port)

    def _plain(self, status, text):
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._common()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _common(self):
        """Headers of every response. A Cross-Origin-Resource-Policy here makes Chrome block TAKAMA's thumbnails."""
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        self._plain(405, "the viewer only reads")

    do_PUT = do_DELETE = do_PATCH = do_POST

    def do_GET(self):
        if not self._host_ok():
            return self._plain(403, "unexpected Host header")
        parts = unquote(urlsplit(self.path).path).split("/", 3)
        if len(parts) != 4 or parts[0] != "" or parts[1] != "v":
            return self._plain(404, "not found")
        full, grant = self.viewer.lookup(parts[2], parts[3])
        self.key = parts[2]
        if full is None:
            return self._plain(404, "this view has expired or never existed; open the file again")
        ext = full.suffix.lstrip(".").lower()
        mime = MIME.get(ext)
        if mime is None:
            return self._plain(404, "the viewer doesn't serve this kind of file")
        try:
            if urlsplit(self.path).query == "small" and KIND_OF.get(ext) in ("image", "video") and ext != "svg":
                data = self.viewer.small(full)
                if data:
                    return self._send("image/png" if data.startswith(b"\x89PNG") else "image/jpeg", data, grant, ext)
                if KIND_OF[ext] == "video":
                    return self._plain(204, "")
            if ext in ("html", "htm", "svg"):
                text = full.read_text(encoding="utf-8", errors="replace")
                try:
                    text = clean_svg(text) if ext == "svg" else clean_html(text)
                except ViewerError as exc:
                    return self._plain(415, str(exc))
                nonce = None
                if grant["notes"] and ext != "svg":
                    nonce = None if grant["scripts"] else secrets.token_urlsafe(18)
                    text = page_notes.add(text, nonce)
                return self._send(mime, text.encode("utf-8"), grant, ext, nonce)
            size = full.stat().st_size
            start, end = self._range(size)
            if start is None:
                return self._plain(416, "bad range")
            left, partial = end - start + 1, (start, end) != (0, size - 1)
            self.send_response(206 if partial else 200)
            self.send_header("Content-Type", mime)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(left))
            if partial:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
            self._headers_for(ext, grant)
            self.end_headers()
            if self.command == "HEAD":
                return None
            with open(full, "rb") as handle:
                handle.seek(start)
                while left > 0:
                    chunk = handle.read(min(256 * 1024, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            return None
        except OSError:
            return self._plain(404, "could not read that file")
        return None

    def _range(self, size):
        """``(start, end)`` of the bytes asked for; ``(0, -1)`` for an empty file, ``(None, None)`` when invalid."""
        header = self.headers.get("Range")
        if size == 0:
            return 0, -1
        if not header:
            return 0, size - 1
        match = re.match(r"^bytes=(\d*)-(\d*)$", header.strip())
        if not match or (not match.group(1) and not match.group(2)):
            return None, None
        if not match.group(1):
            length = int(match.group(2))
            if length == 0:
                return None, None
            return max(0, size - length), size - 1
        start = int(match.group(1))
        end = int(match.group(2)) if match.group(2) else size - 1
        if start >= size or end < start:
            return None, None
        return start, min(end, size - 1)

    def _headers_for(self, ext, grant, nonce=None):
        """The content policy by kind. A PDF gets only frame-ancestors: the browser's reader refuses a sandboxed one."""
        self._common()
        if ext in ("html", "htm", "svg"):
            self.send_header("Content-Security-Policy", self.viewer.csp(grant["scripts"] and ext != "svg", self.key, nonce))
        elif ext != "pdf":
            self.send_header("Content-Security-Policy", "default-src 'none'; sandbox; frame-ancestors "
                             + self.viewer.frame_ancestors())
        else:
            self.send_header("Content-Security-Policy", "frame-ancestors " + self.viewer.frame_ancestors())

    def _send(self, mime, data, grant, ext, nonce=None):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self._headers_for(ext, grant, nonce)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)


# -- cleaning SVG ----------------------------------------------------------------------------------

SVG_NS, XLINK_NS = "http://www.w3.org/2000/svg", "http://www.w3.org/1999/xlink"
_ANIMATION = {"set", "animate", "animatemotion", "animatetransform", "animatecolor"}


def _animates_link(tag, attrs):
    """Whether this is an SVG animation that sets a link, which would restore one that was removed."""
    if not isinstance(tag, str) or tag.rsplit("}", 1)[-1].rsplit(":", 1)[-1].lower() not in _ANIMATION:
        return False
    items = attrs.items() if hasattr(attrs, "items") else attrs
    return any(key.rsplit("}", 1)[-1].rsplit(":", 1)[-1].lower() == "attributename"
               and (value or "").strip().rsplit(":", 1)[-1].lower() == "href" for key, value in items)


def clean_svg(text):
    """An SVG without links out, event attributes or animated links. Parsed as XML, never by pattern; a DTD is refused, so no
    entity is ever expanded or fetched."""
    if re.search(r"<!(DOCTYPE|ENTITY)", text, re.I):
        raise ViewerError("this SVG declares a DTD; TAKAMA doesn't open it")
    ElementTree.register_namespace("", SVG_NS)
    ElementTree.register_namespace("xlink", XLINK_NS)
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError as exc:
        raise ViewerError("this SVG could not be read safely") from exc
    for parent in list(root.iter()):
        for child in list(parent):
            if _animates_link(child.tag, child.attrib):
                parent.remove(child)
    for element in root.iter():
        local = element.tag.rsplit("}", 1)[-1].lower() if isinstance(element.tag, str) else ""
        for key in list(element.attrib):
            name = key.rsplit("}", 1)[-1].lower()
            if (local == "a" and name == "href" and not element.attrib[key].strip().startswith("#")) or name.startswith("on"):
                del element.attrib[key]
    return ElementTree.tostring(root, encoding="unicode")


# -- cleaning HTML ---------------------------------------------------------------------------------

_LINK_ATTRS = {"a": ("href", "ping", "target"), "area": ("href", "ping", "target"), "form": ("action",)}


class _Cleaner(HTMLParser):
    """Drops what could take the frame elsewhere: links that leave the page, ``<base>``, meta refreshes, form actions and
    animated links. Everything else passes through as it is."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.out = []

    def _tag(self, tag, attrs, closing):
        tag_l = tag.lower()
        if tag_l == "base":
            return ""
        if tag_l == "meta" and any(k.lower() == "http-equiv" and (v or "").strip().lower() == "refresh" for k, v in attrs):
            return ""
        if _animates_link(tag_l, attrs):
            return ""
        drop = _LINK_ATTRS.get(tag_l.split(":")[-1], ())
        kept = []
        for key, value in attrs:
            k = key.lower()
            base = k.split(":")[-1]
            if base in drop and not (base == "href" and (value or "").strip().startswith("#")):
                continue
            if k.startswith("on") and tag_l in ("a", "area"):
                continue
            kept.append(key if value is None else key + '="' + html.escape(value, quote=True) + '"')
        return "<" + tag + ("" if not kept else " " + " ".join(kept)) + (" /" if closing else "") + ">"

    def handle_starttag(self, tag, attrs):
        self.out.append(self._tag(tag, attrs, False))

    def handle_startendtag(self, tag, attrs):
        self.out.append(self._tag(tag, attrs, True))

    def handle_endtag(self, tag):
        self.out.append("</" + tag + ">")

    def handle_data(self, data):
        self.out.append(data)

    def handle_entityref(self, name):
        self.out.append("&" + name + ";")

    def handle_charref(self, name):
        self.out.append("&#" + name + ";")

    def handle_comment(self, data):
        self.out.append("<!--" + data + "-->")

    def handle_decl(self, decl):
        self.out.append("<!" + decl + ">")

    def handle_pi(self, data):
        self.out.append("<?" + data + ">")

    def unknown_decl(self, data):
        self.out.append("<![" + data + "]>")


def clean_html(text):
    cleaner = _Cleaner()
    cleaner.feed(text)
    cleaner.close()
    return "".join(cleaner.out) + html.escape(cleaner.rawdata)
