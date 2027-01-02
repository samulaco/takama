"""References: files and links the owner drops on a project, filed by a visible rule and logged in ``References.md``.

Where: the folder named in the project note's ``references-folder:`` or ``sources-folder:`` (``{date}`` is today), else
``Input/References/<date>/`` or ``Input/Sources/<date>/``. World "desk" files into ``<desk>/Main/Inbox/<date>/``.
Nothing is overwritten, filed twice, or put in a protected folder. Undo moves a file to the Trash.
Only the owner's page can add references, never an agent.
"""
from __future__ import annotations

import hashlib
import os
import posixpath
import re
import secrets
import stat
import threading
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from agents import resident_home
from core import studio_base
from core import write_scope

MAX_BYTES = 200 * 1024 * 1024
UNDO_WINDOW = 24 * 3600
LOG = "References.md"
TYPES = {
    "image": {"png", "jpg", "jpeg", "gif", "webp", "svg", "heic", "heif", "avif", "tif", "tiff", "bmp"},
    "video": {"mp4", "mov", "m4v", "webm"},
    "audio": {"mp3", "wav", "m4a", "aif", "aiff", "flac", "ogg"},
    "page": {"html", "htm"},
    "source": {"pdf", "md", "markdown", "txt", "rtf", "csv", "json", "docx", "pptx", "key", "pages", "epub"},
    "design": {"fig", "sketch", "psd", "ai", "eps", "xd", "afdesign", "afphoto", "blend", "c4d", "obj", "fbx",
               "glb", "gltf", "usdz", "ttf", "otf", "woff", "woff2", "procreate"},
}
TYPE_OF = {ext: kind for kind, exts in TYPES.items() for ext in exts}
SOURCES = {"source"}  # filed as sources, not references
DESK = "desk"
DESK_INBOX = "Main/Inbox"
FROM = {"finder": "Finder", "browser": "a browser", "pasted": "pasted", "link": "a link"}
_UNSAFE = re.compile(r"[\x00-\x1f\x7f/\\:]+")


class FilingError(Exception):
    """A file that can't be filed; the owner reads the message."""


# -- names and types -------------------------------------------------------------------------------

def type_of(name):
    return TYPE_OF.get(name.rsplit(".", 1)[-1].lower() if "." in name else "")


def _split(name):
    """A file name as its stem and its ending, dot included."""
    stem, dot, ext = name.rpartition(".")
    return (stem, "." + ext if ext else "") if dot else (name, "")


def _free(name, taken):
    """``name``, else ``stem-2.ext``, ``stem-3.ext``: the first that is not ``taken``."""
    stem, ending = _split(name)
    candidate, n = name, 2
    while taken(candidate):
        candidate, n = stem + "-" + str(n) + ending, n + 1
    return candidate


def safe_name(name):
    """The original file name without folders, control characters or leading dots."""
    name = unicodedata.normalize("NFC", str(name or ""))
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = _UNSAFE.sub("-", name)
    name = " ".join(name.split()).strip(" .-")
    if not name:
        return "reference"
    stem, ending = _split(name)
    return (stem[:110].rstrip(" .-") or "reference") + ending[:13].lower()


def _clean_note(note):
    if note is not None and (not isinstance(note, str) or len(note) > 500):
        raise FilingError("a note is at most 500 characters")
    return (note or "").strip() or None


def _now():
    return datetime.now(timezone.utc)


def _frontmatter(note):
    """The fields at the top of a project note."""
    try:
        text = Path(note).read_text(encoding="utf-8")
    except OSError:
        return {}
    if not text.startswith("---\n"):
        return {}
    block = text[4:].split("\n---", 1)[0]
    out = {}
    for line in block.splitlines():
        match = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if match:
            out[match.group(1)] = match.group(2).strip().strip('"').strip("'")
    return out


# -- opening without links -------------------------------------------------------------------------

def _plain_file(fd, what):
    """Refuse anything but a plain file with one name: a second name could be a protected document."""
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        os.close(fd)
        raise FilingError(what + " is not a plain file of its own; TAKAMA leaves it alone")
    return info


_FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _open_folder(project, parts, *, create=False):
    """The descriptor of ``project/parts...``, opened one name at a time without following a link. Do all later work relative to
    it: an agent may swap a parent folder for a link after the check."""
    fd = os.open(project, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in parts:
            if part in ("", ".", "..") or part.startswith("."):
                raise FilingError("a folder inside the project, written relative to it")
            if create:
                try:
                    os.mkdir(part, 0o755, dir_fd=fd)
                except FileExistsError:
                    pass
            try:
                inner = os.open(part, _FOLDER, dir_fd=fd)
            except OSError as exc:
                raise FilingError("that folder changed while filing; TAKAMA stopped") from exc
            os.close(fd)
            fd = inner
        return fd
    except BaseException:
        os.close(fd)
        raise


def _open_log(folder_fd, mode):
    """References.md in an open folder, never through a link: an agent can write the project."""
    flags = os.O_NOFOLLOW | (os.O_RDONLY if mode == "r" else os.O_WRONLY | os.O_APPEND | os.O_CREAT)
    try:
        fd = os.open(LOG, flags, 0o644, dir_fd=folder_fd)
    except FileNotFoundError:
        if mode == "r":
            raise
        raise FilingError(LOG + " here could not be opened; TAKAMA leaves it alone")
    except OSError as exc:
        raise FilingError(LOG + " here is a link or not a file; TAKAMA leaves it alone") from exc
    _plain_file(fd, LOG + " here")
    return os.fdopen(fd, mode, encoding="utf-8")


def _exists(folder_fd, name):
    try:
        os.stat(name, dir_fd=folder_fd, follow_symlinks=False)
        return True
    except FileNotFoundError:
        return False


def _place(src_fd, src, dst_fd, dst):
    """Give ``src`` the name ``dst``, never replacing a file that appeared there meanwhile."""
    try:
        os.link(src, dst, src_dir_fd=src_fd, dst_dir_fd=dst_fd, follow_symlinks=False)
    except FileExistsError:
        raise FilingError("a file with that name appeared at the same moment; drop it again")
    except OSError:
        if _exists(dst_fd, dst):
            raise FilingError("a file with that name appeared at the same moment; drop it again")
        os.rename(src, dst, src_dir_fd=src_fd, dst_dir_fd=dst_fd)
        return
    os.unlink(src, dir_fd=src_fd)


def _chunks(fd):
    """All the bytes of an open file, from its start."""
    os.lseek(fd, 0, os.SEEK_SET)
    return iter(lambda: os.read(fd, 1024 * 1024), b"")


def _cell(text):
    """Text that fits one cell of a Markdown table."""
    return " ".join(str(text or "").split()).replace("|", "\\|")


class ReferenceDesk:
    """Files, moves and removes references for the owner. ``clock`` and ``trash`` are replaced in tests."""
    def __init__(self, studio, vault, *, host_dir=write_scope.HOST, trash=None, clock=_now):
        self.studio = studio
        self.vault = Path(os.path.realpath(vault))
        self.scope = write_scope.WriteScope(self.vault, [], host=host_dir)
        self.trash = Path(trash) if trash else Path.home() / ".Trash"
        self.clock = clock
        self.lock = threading.Lock()

    # -- where files go ----------------------------------------------------------------------------

    def desk_folder(self):
        """Main's desk folder. Read at use, so a demo host's setting applies."""
        return self.vault / studio_base.DESK_FOLDER

    def _ensure_desk(self):
        """Make Main's desk folder, never through a link."""
        os.close(_open_folder(self.vault, Path(studio_base.DESK_FOLDER).parts, create=True))

    def project(self, world):
        """``(record, folder)`` for a world, or for Main's desk."""
        if world == DESK:
            folder = Path(os.path.realpath(self.desk_folder()))
            try:
                folder.relative_to(self.vault)
            except ValueError:
                raise FilingError("Main's desk is outside the vault")
            if self.scope.tier(folder) is not None:
                raise FilingError("Main's desk folder is protected")
            return {"id": DESK, "folder": str(folder)}, folder
        record = self.studio.store.tables.get("worlds", {}).get(world)
        if record is None:
            raise FilingError("drop references on a project")
        folder = Path(os.path.realpath(record["folder"]))
        try:
            folder.relative_to(self.vault)
        except ValueError:
            raise FilingError("that project is outside the vault")
        if self.scope.tier(folder) is not None:
            raise FilingError("that project's folder is protected")
        return record, folder

    def target_folder(self, world, kind, *, today=None):
        """``(folder, rule)`` for a file of ``kind`` dropped on ``world``; the owner is shown the rule."""
        _, folder = self.project(world)
        today = today or self.clock().astimezone().strftime("%Y-%m-%d")
        if str(folder.relative_to(self.vault)) == resident_home.FOLDER:
            return self._inside_project(folder, "Gifts"), "what Robin leaves on Hotaru's moon"
        if world == DESK:
            return self._inside_project(folder, DESK_INBOX + "/" + today), "Main's inbox, by date"
        key = "sources-folder" if kind in SOURCES else "references-folder"
        named = _frontmatter(folder / (folder.name + ".md")).get(key)
        if named:
            rel = named.replace("{date}", today).strip().rstrip("/")
            rule = "the project's " + key + " (" + named + ")"
        else:
            rel = ("Input/Sources/" if kind in SOURCES else "Input/References/") + today
            rule = "the default for " + ("sources" if kind in SOURCES else "references")
        return self._inside_project(folder, rel), rule

    def _inside_project(self, project, rel):
        """A folder inside the project that may be filed into, from its relative path."""
        if not isinstance(rel, str) or len(rel) > 300 or "\0" in rel or "\\" in rel or rel.startswith("/"):
            raise FilingError("a folder inside the project, written relative to it")
        normalized = posixpath.normpath(rel.strip().strip("/") or ".")
        if normalized.startswith("..") or any(p.startswith(".") for p in normalized.split("/") if p != "."):
            raise FilingError("a folder inside the project, written relative to it")
        target = Path(os.path.realpath(project / normalized))
        try:
            target.relative_to(project)
        except ValueError:
            raise FilingError("that folder is outside the project")
        if self.scope.tier(target) is not None:
            raise FilingError("TAKAMA never files into protected or tool folders")
        if target.exists() and not target.is_dir():
            raise FilingError("that is a file, not a folder")
        return target

    def _unique(self, folder_fd, name):
        return _free(name, lambda new: _exists(folder_fd, new) or new.casefold() == LOG.casefold())

    def _folder_fd(self, world, folder, *, create=False):
        """The open descriptor of a vault-relative folder inside the world's project."""
        _, project = self.project(world)
        if world == DESK and create:
            self._ensure_desk()
        try:
            parts = Path(folder).relative_to(project).parts if Path(folder).is_absolute() else \
                Path(folder).relative_to(self.rel(project)).parts
        except ValueError as exc:
            raise FilingError("that folder is outside the project") from exc
        return _open_folder(project, parts, create=create)

    def rel(self, path):
        return Path(path).relative_to(self.vault).as_posix()

    # -- filing ------------------------------------------------------------------------------------

    def file(self, world, name, stream, length, *, source="finder", note=None, by="Robin"):
        """Stream one dropped file into its folder and return its record. A file already in the project is not filed twice."""
        if source not in FROM:
            raise FilingError("unknown source")
        note = _clean_note(note)
        if not isinstance(length, int) or length < 0:
            raise FilingError("the file's size is missing")
        if length > MAX_BYTES:
            raise FilingError("files up to " + str(MAX_BYTES // (1024 * 1024)) + " MB can be dropped")
        clean = safe_name(name)
        if clean.casefold() == LOG.casefold():
            clean = clean[:-3] + "-file.md"
        kind = type_of(clean)
        if kind is None:
            raise FilingError(clean + ": TAKAMA files images, video, sound, PDFs, text, pages and design files")
        folder, rule = self.target_folder(world, kind)
        dfd = self._folder_fd(world, folder, create=True)
        temp = ".takama-upload-" + secrets.token_hex(6)
        digest, written = hashlib.sha256(), 0
        try:
            with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=dfd), "wb") as handle:
                while written < length:
                    chunk = stream.read(min(1024 * 1024, length - written))
                    if not chunk:
                        break
                    handle.write(chunk)
                    digest.update(chunk)
                    written += len(chunk)
            if written != length:
                raise FilingError("the upload stopped before the whole file arrived")
            fingerprint = digest.hexdigest()
            with self.lock:
                existing = self._by_fingerprint(world, fingerprint)
                if existing is not None and (self.vault / existing["path"]).is_file():
                    return {**existing, "duplicate": True, "dropped": clean, "rule": rule}
                with _open_log(dfd, "a") as log:
                    final = self._unique(dfd, clean)
                    _place(dfd, temp, dfd, final)
                    info = os.stat(final, dir_fd=dfd, follow_symlinks=False)
                    record = {"id": "ref_" + secrets.token_urlsafe(9), "world": world, "path": self.rel(folder / final),
                              "name": final, "folder": self.rel(folder), "kind": kind, "bytes": written,
                              "fingerprint": fingerprint, "source": source, "note": note,
                              "by": by, "at": self.clock().isoformat(), "rule": rule, "inode": [info.st_dev, info.st_ino]}
                    try:
                        self._log_write(log, record)
                    except OSError:
                        os.unlink(final, dir_fd=dfd)
                        raise
                self.studio.store.commit({"references": {record["id"]: record}})
            return {**record, "duplicate": False}
        finally:
            try:
                os.unlink(temp, dir_fd=dfd)
            except FileNotFoundError:
                pass
            os.close(dfd)

    def link(self, world, url, *, note=None, by="Robin"):
        """Record a web link as a reference. Nothing is downloaded."""
        if not isinstance(url, str) or not re.match(r"^https?://[^\s<>\"']{3,2000}$", url):
            raise FilingError("give a web address that starts with http:// or https://")
        note = _clean_note(note)
        folder, rule = self.target_folder(world, "image")
        record = {"id": "ref_" + secrets.token_urlsafe(9), "world": world, "path": None, "url": url,
                  "name": url, "folder": self.rel(folder), "kind": "link", "bytes": 0, "fingerprint": None,
                  "source": "link", "note": note, "by": by, "at": self.clock().isoformat(),
                  "rule": rule}
        dfd = self._folder_fd(world, folder, create=True)
        try:
            with self.lock:
                with _open_log(dfd, "a") as log:
                    self._log_write(log, record)
                self.studio.store.commit({"references": {record["id"]: record}})
        finally:
            os.close(dfd)
        return record

    def _by_fingerprint(self, world, fingerprint):
        for record in self.studio.store.tables.get("references", {}).values():
            if record.get("world") == world and record.get("fingerprint") == fingerprint:
                return record
        return None

    def get(self, ref_id):
        record = self.studio.store.tables.get("references", {}).get(ref_id)
        if record is None:
            raise FilingError("unknown reference")
        return record

    # -- undo and move -----------------------------------------------------------------------------

    def undo(self, ref_id):
        """Take a reference back out: its file goes to the Trash and its row goes."""
        with self.lock:
            record = self.get(ref_id)
            dfd = self._folder_fd(record["world"], record["folder"])
            try:
                if record.get("path"):
                    if (self.clock() - datetime.fromisoformat(record["at"])).total_seconds() > UNDO_WINDOW:
                        raise FilingError("this reference was added more than a day ago; move it in Finder")
                    held = self._held_file(dfd, record)
                    if held is not None:
                        fd, info = held
                        try:
                            if self._fingerprint_fd(fd) != record["fingerprint"]:
                                raise FilingError("this file changed after it was added; TAKAMA leaves it alone")
                            staged = self._stage(dfd, record["name"], dfd, info)
                            self._to_trash(dfd, staged, record["name"], fd, info)
                        finally:
                            os.close(fd)
                self._log_remove(dfd, ref_id)
            finally:
                os.close(dfd)
            self.studio.store.commit({"references": {ref_id: None}})
        return {**record, "undone": True}

    def move(self, ref_id, folder_rel):
        """Refile a reference into another folder of the same project, written relative to it."""
        with self.lock:
            record = self.get(ref_id)
            _, project = self.project(record["world"])
            target = self._inside_project(project, folder_rel)
            if not record.get("path"):
                raise FilingError("a link has no file to move")
            sfd = self._folder_fd(record["world"], record["folder"])
            try:
                held = self._held_file(sfd, record)
                if held is None:
                    raise FilingError("the file is no longer where TAKAMA put it")
                fd, info = held
                os.close(fd)
                tfd = self._folder_fd(record["world"], target, create=True)
                try:
                    with _open_log(tfd, "a") as log:
                        staged = self._stage(sfd, record["name"], tfd, info)
                        final = self._unique(tfd, record["name"])
                        _place(tfd, staged, tfd, final)
                        moved = {**record, "path": self.rel(target / final), "name": final, "folder": self.rel(target),
                                 "rule": "moved by Robin"}
                        self._log_write(log, moved)
                finally:
                    os.close(tfd)
                self._log_remove(sfd, ref_id)
            finally:
                os.close(sfd)
            self.studio.store.commit({"references": {ref_id: moved}})
        return moved

    def _held_file(self, folder_fd, record):
        """``(fd, info)`` of the file TAKAMA placed, checked to be the same plain file. None when it is gone."""
        try:
            fd = os.open(record["name"], os.O_RDONLY | os.O_NOFOLLOW, dir_fd=folder_fd)
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise FilingError("the file is no longer where TAKAMA put it") from exc
        info = _plain_file(fd, "the file")
        if record.get("inode") and [info.st_dev, info.st_ino] != list(record["inode"]):
            os.close(fd)
            raise FilingError("this is not the file TAKAMA put here; TAKAMA leaves it alone")
        return fd, info

    @staticmethod
    def _stage(src_fd, name, dst_fd, info):
        """Rename the checked file to a private name, then confirm it is still the same file. One swapped in meanwhile goes back
        and is never deleted."""
        staged = ".takama-move-" + secrets.token_hex(8)
        os.rename(name, staged, src_dir_fd=src_fd, dst_dir_fd=dst_fd)
        now = os.stat(staged, dir_fd=dst_fd, follow_symlinks=False)
        if (now.st_dev, now.st_ino) != (info.st_dev, info.st_ino):
            try:
                _place(dst_fd, staged, src_fd, name)
            except FilingError:
                pass
            raise FilingError("the file changed while TAKAMA moved it; nothing was moved")
        return staged

    def _same_disk(self, info):
        return os.stat(self.trash).st_dev == info.st_dev

    def _to_trash(self, folder_fd, staged, name, fd, info):
        """Into the Trash: a rename on the same disk, else a copy of the checked file."""
        self.trash.mkdir(parents=True, exist_ok=True)
        target = self.trash / _free(name, lambda new: os.path.lexists(self.trash / new))
        if self._same_disk(info):
            os.rename(staged, str(target), src_dir_fd=folder_fd)
            return
        with os.fdopen(os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644), "wb") as out:
            for chunk in _chunks(fd):
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        os.unlink(staged, dir_fd=folder_fd)

    def recent(self, world, limit=24):
        records = [r for r in self.studio.store.tables.get("references", {}).values() if r.get("world") == world]
        return sorted(records, key=lambda r: r["at"], reverse=True)[:limit]

    @staticmethod
    def _fingerprint_fd(fd):
        digest = hashlib.sha256()
        for chunk in _chunks(fd):
            digest.update(chunk)
        return digest.hexdigest()

    # -- References.md -----------------------------------------------------------------------------

    def _log_write(self, handle, record):
        if record.get("url"):
            link = "[" + _cell(record["url"])[:80] + "](" + record["url"].replace(" ", "%20").replace(")", "%29") + ")"
        else:
            link = "[" + _cell(record["name"]) + "](" + quote(record["name"]) + ")"
        at = datetime.fromisoformat(record["at"]).astimezone().strftime("%Y-%m-%d %H:%M")
        row = ("| " + link + " | " + at + " | " + _cell(record["by"]) + " | " + FROM.get(record["source"], "") + " | "
               + ("`" + record["fingerprint"][:12] + "`" if record.get("fingerprint") else "") + " | "
               + _cell(record.get("note")) + " | <!-- " + record["id"] + " -->\n")
        if os.fstat(handle.fileno()).st_size == 0:
            handle.write("---\ntype: references\ncreated: " + record["at"][:10] + "\n---\n\n# References\n\n"
                         "Files and links Robin added through TAKAMA, one row each. The fingerprint is the "
                         "start of the file's SHA-256, so TAKAMA can spot the same file dropped twice.\n\n"
                         "| File | Added | By | From | Fingerprint | Note |\n|---|---|---|---|---|---|\n")
        handle.write(row)
        handle.flush()

    def _log_remove(self, folder_fd, ref_id):
        """Drop a reference's row. The log is replaced by a new file, never written through its name."""
        try:
            with _open_log(folder_fd, "r") as handle:
                lines = handle.read().splitlines(keepends=True)
        except (OSError, FilingError):
            return
        kept = [line for line in lines if "<!-- " + ref_id + " -->" not in line]
        if kept == lines:
            return
        temp = ".takama-log-" + secrets.token_hex(6)
        with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=folder_fd), "w",
                       encoding="utf-8") as handle:
            handle.write("".join(kept))
        os.rename(temp, LOG, src_dir_fd=folder_fd, dst_dir_fd=folder_fd)
