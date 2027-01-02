"""Show in Finder: select a vault file or folder in Finder, on the owner's say only.

``open -R`` selects and never opens or runs the file. The path must pass the viewer's rules, and links are refused.
"""
from __future__ import annotations

import os
import posixpath
import subprocess
from pathlib import Path

from agents import read_scope
from core import studio_base
from work import viewer as viewer_mod

OPEN = "/usr/bin/open"


def _run(argv):
    subprocess.run(argv, check=False, timeout=10, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, shell=False)


def reveal(viewer, rel, *, opener=None):
    """Select ``rel``, a vault-relative file or folder. Tests pass an ``opener`` so they never run ``open``."""
    if not isinstance(rel, str) or not rel.strip().strip("/"):
        raise studio_base.ToolError("give a vault-relative path")
    try:
        full = viewer.resolve(rel)
    except viewer_mod.ViewerError:
        full = viewer.resolve(rel, folder=True)
    normalized = posixpath.normpath(rel.strip().strip("/"))
    vault = Path(os.path.realpath(viewer.vault))
    if (vault / normalized).is_symlink() or read_scope._linked(vault, vault / normalized):
        raise studio_base.ToolError("TAKAMA doesn't show links in Finder")
    if full == vault:
        raise studio_base.ToolError("give a file or folder inside the vault")
    (opener or _run)([OPEN, "-R", str(full)])
    return {"revealed": viewer.rel(full)}
