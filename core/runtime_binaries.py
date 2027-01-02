"""Finds each brand's command without running it.

In order: its ``TAKAMA_<BRAND>_BIN`` override, the PATH, then the usual places, since an app opened from the Finder
gets no shell PATH.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

PROVIDERS = ("claude", "codex", "gemini", "hermes")
ENV_VARS = {name: "TAKAMA_" + name.upper() + "_BIN" for name in PROVIDERS}

COMMANDS = {"gemini": "agy"}  # where it differs from the brand's name


def _candidates(provider, home):
    command = COMMANDS.get(provider, provider)
    common = [home / ".local/bin" / command, Path("/opt/homebrew/bin") / command, Path("/usr/local/bin") / command]
    if provider == "claude":
        common.append(home / ".claude/local/claude")
    if provider == "codex":
        common.append(Path("/Applications/ChatGPT.app/Contents/Resources/codex"))
        common.append(Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"))
    if provider == "gemini":
        common.append(Path("/Applications/Gemini.app/Contents/Helpers/agy"))
    return common


def _usable(path):
    return path.is_file() and os.access(path, os.X_OK)


def resolve(provider, *, which=shutil.which, environment=None, home=None):
    """The brand's executable path. Raises when none is usable."""
    if provider not in PROVIDERS:
        raise ValueError("unknown provider: " + repr(provider))
    env = os.environ if environment is None else environment
    override = env.get(ENV_VARS[provider])
    if override:
        path = Path(os.path.expandvars(override)).expanduser()
        if _usable(path):
            return str(path)
    found = which(COMMANDS.get(provider, provider))
    if found:
        return found
    for path in _candidates(provider, Path(home) if home else Path.home()):
        if _usable(path):
            return str(path)
    raise FileNotFoundError(provider + " executable not found; set " + ENV_VARS[provider])
