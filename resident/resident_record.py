"""Every version of what Hotaru makes, kept for the owner, with a picture of each page as it looked then.

Copies go to ``Projects/TAKAMA/Hotaru/<day>/<time> <name>``, outside the folder he writes in, so nobody writes over one.
``Hotaru Record.md`` there lists them, newest first.
"""
from datetime import datetime, timedelta
import os
from pathlib import Path
import shutil
import tempfile
import threading

from work import capture
from agents.resident_home import FOLDER

RECORD = "Projects/TAKAMA/Hotaru"
INDEX = "Hotaru Record.md"
APART = ("TAKAMA", "Gifts")  # in his folder, but not kept here
BIGGEST = 64 * 1024 * 1024
SHOTS = "WIP · Screens · "  # then <day> <time> <page>.png
SKY = "--default-background-color=05070cff"  # the sky behind his see-through moon


class Keeper:
    def __init__(self, resident, shoot=None):
        self.r, self.shoot = resident, shoot or self._photograph
        self._seen, self._tried, self._busy = {}, set(), threading.Lock()

    def root(self):
        return Path(os.path.realpath(self.r.studio.vault)) / RECORD

    def _his(self):
        home = Path(os.path.realpath(self.r.studio.vault)) / FOLDER
        for here, dirs, files in os.walk(home, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (Path(here) / d).is_symlink()
                             and not (Path(here) == home and d in APART))
            for name in sorted(files):
                path = Path(here) / name
                if not name.startswith(".") and not path.is_symlink() and not (Path(here) == home and name == home.name + ".md"):
                    yield path, path.relative_to(home).as_posix()

    def kept(self):
        """``{name: [file, ...]}``, oldest first, without the pictures TAKAMA took."""
        out = {}
        root = self.root()
        for day in sorted(d for d in root.iterdir() if d.is_dir() and not d.is_symlink()) if root.is_dir() else ():
            for f in sorted(day.iterdir()):
                stamp, _, name = f.name.partition(" ")
                if len(stamp) == 6 and stamp.isdigit() and not (f.suffix == ".png" and f.with_suffix("").is_file()):
                    out.setdefault(name, []).append(f)
        return out

    def keep(self):
        """Copy what changed since the last look, each at the next free second. Returns how many versions were added."""
        new = [(p, rel, s) for p, rel in self._his() for s in [p.stat()]
               if self._seen.get(rel) != (s.st_mtime, s.st_size) and s.st_size <= BIGGEST]
        if not new:
            return 0
        before, added = self.kept(), 0
        for path, rel, stat in new:
            name, data = rel.replace("/", " · "), path.read_bytes()
            last = before.get(name, [None])[-1]
            if last is None or last.read_bytes() != data:
                at = datetime.fromtimestamp(stat.st_mtime)
                while True:
                    copy = self.root() / at.strftime("%Y-%m-%d") / (at.strftime("%H%M%S") + " " + name)
                    copy.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        with copy.open("xb") as out:
                            out.write(data)
                        break
                    except FileExistsError:
                        at += timedelta(seconds=1)
                os.utime(copy, (stat.st_mtime, stat.st_mtime))
                added += 1
            self._seen[rel] = (stat.st_mtime, stat.st_size)
        if added:
            self.write()
            threading.Thread(target=self.pictures, name="takama-hotaru-pictures", daemon=True).start()
        return added

    # -- pictures ----------------------------------------------------------------------------------

    def pictures(self):
        """A picture of every kept page that has none. One at a time, each page tried once while TAKAMA runs."""
        with self._busy:
            took = 0
            for name, files in self.kept().items():
                for f in files:
                    target = f.with_name(f.name + ".png")
                    if f.suffix.lower() not in capture.PAGES or target.exists() or f in self._tried:
                        continue
                    self._tried.add(f)
                    try:
                        self.shoot(f, name, target)
                        took += target.is_file()
                    except Exception:
                        continue
            if took:
                self.write()
            return took

    def _photograph(self, page, name, target):
        """Photograph a kept page at its own address, so it finds what it shows from his folder. Only its own text is the
        kept one."""
        own = FOLDER + "/" + name.replace(" · ", "/")
        sees, viewer = self.r.self._sees(), self.r.host.viewer
        with tempfile.TemporaryDirectory(prefix="takama-record-") as scratch, \
                capture.VaultServer(lambda rel: rel == own or sees(rel),
                                    lambda rel: page if rel == own else viewer.resolve(rel)) as server:
            out = Path(scratch) / "page.png"
            capture.shoot(server.url(own), "desktop", 2500, False, out,
                          runner=lambda argv, limit: capture.run_process([argv[0], SKY, *argv[1:]], limit))
            shutil.copyfile(out, target)

    # -- what the owner reads ----------------------------------------------------------------------

    def write(self):
        root, days = self.root(), {}
        for name, files in self.kept().items():
            for i, f in enumerate(files):
                days.setdefault(f.parent.name, []).append((f.name[:6], name, f, i + 1, len(files)))
        lines = ["---", "summary: Every version of what Hotaru made, newest first, with a picture of each page.",
                 "updated: " + max(days, default=""), "generated: by TAKAMA (resident_record.py)", "---", "", "# Hotaru Record", ""]
        for day in sorted(days, reverse=True):
            lines += ["## " + day, ""]
            for stamp, name, f, n, total in sorted(days[day], key=lambda x: (x[0], x[1]), reverse=True):
                where = RECORD + "/" + day + "/" + f.name
                own = name.startswith(SHOTS)
                said = "Hotaru looked at " + name[len(SHOTS):].split(" ", 2)[-1].rsplit(".", 1)[0] if own else name
                lines.append("- " + stamp[:2] + ":" + stamp[2:4] + " [[" + where + "|" + said + "]]"
                             + (", version " + str(n) + " of " + str(total) if total > 1 else ""))
                shown = f.with_name(f.name + ".png") if f.suffix.lower() in capture.PAGES else f
                if shown.suffix.lower() in capture.STILLS and shown.is_file():
                    lines.append("  ![[" + RECORD + "/" + day + "/" + shown.name + "|480]]")
            lines.append("")
        root.mkdir(parents=True, exist_ok=True)
        (root / INDEX).write_text("\n".join(lines), encoding="utf-8")

    def view(self):
        """Where the list is, and the newest picture of each page by its path in his folder."""
        found = {}
        for name, files in self.kept().items():
            shown = files[-1].with_name(files[-1].name + ".png")
            if shown.is_file():
                found[FOLDER + "/" + name.replace(" · ", "/")] = RECORD + "/" + shown.parent.name + "/" + shown.name
        return {"record": RECORD + "/" + INDEX if (self.root() / INDEX).is_file() else None, "pictures": found}
