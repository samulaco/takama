"""What a seat's own sandbox lets it do, for the tests that try one for real. It has no tests of its own."""
import json
import os
import re
import sys
import unittest
from pathlib import Path

from agents import grants

SEATBELT = sys.platform == "darwin" and os.path.exists("/usr/bin/sandbox-exec")
needs_seatbelt = unittest.skipUnless(SEATBELT, "needs macOS Seatbelt")

# Where a test puts what a Gemini seat may not write: such a seat may write tempfile's own folder.
OUT_OF_ITS_TEMP = "/private/tmp" if SEATBELT else None


def codex_profile(flags):
    """The parent profile and {path: access} in a Codex flag list."""
    for flag in flags:
        if flag.startswith("permissions." + grants.CODEX_PROFILE + "="):
            entries = re.findall(r'"((?:[^"\\]|\\.)*)"="(read|write|deny)"', flag)
            return re.search(r'extends="([^"]+)"', flag).group(1), {json.loads('"' + k + '"'): v for k, v in entries}
    return None, {}


def codex_writable(flags):
    """The folders a Codex flag list opens for writing: the grant's roots and the work folder."""
    return [path for path, access in codex_profile(flags)[1].items() if access == "write"]


def gemini_profile(scope, base, *, home=None, work=None, tmp=None, **rules):
    """The Seatbelt text of a Gemini seat whose own folders are in ``base``. ``home`` is the owner's home folder;
    its default holds nothing the test reads."""
    home = Path(home or Path(base) / "home")
    return grants.agy_seatbelt(scope, work_dir=work or Path(base) / "work", tmp_dir=tmp or Path(base) / "tmp",
                               gemini_home=home / ".gemini", home=home, **rules)


def inside(text, base):
    """The start of a command that runs a program under this Seatbelt text."""
    profile = Path(base) / "seat.sb"
    profile.write_text(text)
    return ["/usr/bin/sandbox-exec", "-f", str(profile)]
