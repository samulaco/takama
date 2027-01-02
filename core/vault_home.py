"""Where the owner's home folder is: the one with AGENTS.md, SECURITY.md, Projects/ and Operations/.

In order: ``TAKAMA_HOME``, the vault four folders above this code, or ``home/`` beside it.
"""
from __future__ import annotations

import os
from pathlib import Path

from core.paths import ROOT


def find(code=None, environment=None):
    environment = os.environ if environment is None else environment
    named = environment.get("TAKAMA_HOME")
    if named:
        return Path(named).expanduser().resolve()
    here = Path(code).resolve().parent if code else ROOT
    if len(here.parents) > 3 and (here.parents[3] / "AGENTS.md").is_file():
        return here.parents[3]
    return here / "home"
