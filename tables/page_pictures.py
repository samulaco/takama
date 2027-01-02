"""A picture of each page an agent hands in, taken by the host, so its card shows the page instead of a file name.

The page opens without network, and reads only the files that agent may read.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import threading
from pathlib import Path, PurePosixPath

from core.studio_base import ToolError
from tables.spatial_base import _visible_file
from work import capture
from work import viewer as viewer_mod

TABLE = "page_pictures"  # report -> {"page", "picture"}
FOLDER = "TAKAMA/Pictures"
WAIT_MS = 1200


class PagePictures:
    def __init__(self, studio, viewer, *, shoot=None, run=None):
        self.studio, self.viewer, self.shoot = studio, viewer, shoot or capture.shoot
        self.run = run or (lambda fn: threading.Thread(target=fn, name="takama-page-picture", daemon=True).start())

    def of(self, entry_id):
        """{"page", "picture"} for a report, once its page was photographed."""
        return self.studio.store.tables.get(TABLE, {}).get(entry_id)

    def heard(self, agent, entry):
        """A report came in: photograph the first page it names."""
        if self.viewer is None:
            return
        page = next((r["path"] for r in entry.get("receipts") or [] if r.get("exists") and not r.get("folder")
                     and PurePosixPath(r["path"]).suffix.lower() in (".html", ".htm")), None)
        if page:
            self.run(lambda: self._take(agent, entry["id"], page))

    def _take(self, agent, entry_id, page):
        try:
            picture = self._picture(agent, page)
        except (capture.CaptureError, ToolError, viewer_mod.ViewerError, ValueError, OSError):
            return
        self.studio.store.commit({TABLE: {entry_id: {"page": page, "picture": picture}}})

    def _picture(self, agent, page):
        """The picture's path in the vault. An unchanged page keeps the picture it has."""
        vault = Path(os.path.realpath(self.studio.vault))
        home = Path(os.path.realpath(self.studio.store.tables["worlds"][agent["world"]]["folder"])) / FOLDER
        home.relative_to(vault)
        allowed = _visible_file(self.studio, self.viewer, agent, design=True)
        if not allowed(page) or any(p.is_symlink() for p in (home, home.parent)):
            raise ValueError("not a page of this project")
        source = self.viewer.resolve(page)
        stamp = hashlib.sha256((page + ":" + str(source.stat().st_mtime_ns)).encode("utf-8")).hexdigest()[:12]
        out = home / (capture.slug(source.stem) + "-" + stamp + ".png")
        if not out.exists():
            home.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="takama-page-") as scratch, \
                    capture.VaultServer(allowed, self.viewer.resolve) as server:
                shot = Path(scratch) / "page.png"
                self.shoot(server.url(page), "desktop", WAIT_MS, False, shot)
                shutil.copyfile(shot, out)
        return out.relative_to(vault).as_posix()
