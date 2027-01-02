"""Where the owner's own privacy.json and charter.json are.

In the folder ``TAKAMA_SETTINGS`` names, else beside this code. That folder must be outside the home folder agents
work in, or an agent could widen its own access: when it is inside, or holds no privacy.json, TAKAMA does not start.
"""
from __future__ import annotations

import os
from pathlib import Path

from core.paths import ROOT
from core import vault_home

NAMES = ("privacy.json", "charter.json")


def find(name, environment=None):
    if name not in NAMES:
        raise ValueError("not a settings file: " + str(name))
    environment = os.environ if environment is None else environment
    folder = environment.get("TAKAMA_SETTINGS")
    if not folder:
        return ROOT / name
    own = Path(os.path.realpath(Path(folder).expanduser())) / name
    if not own.is_file():
        if name == "privacy.json":   # the shipped list would open the folders the owner closed
            raise RuntimeError("Your list of private folders is missing: " + str(own) + ". Put it back from a backup, or run "
                               "python3 start.py --setup and name your private folders again.")
        return ROOT / name
    home = Path(os.path.realpath(vault_home.find(environment=environment)))
    if own == home or home in own.parents:
        raise RuntimeError("TAKAMA_SETTINGS is inside the home folder, where agents work. Keep " + name
                           + " outside it, so no agent can change what agents may read or start.")
    return own
