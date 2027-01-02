"""Hotaru's line of thought: what he turned to, why, and the words he wrote while working, each with its time.

Every line is something that happened or something he wrote, never a guess about him. A brand that keeps no session log on
this Mac shows only the steps.
"""
from datetime import datetime
import threading

from agents import session_words
from agents.resident_home import FOLDER
from core import messaging
from resident import resident_record

TABLE = "resident_trail"  # one row for each line
KEPT = 800
PAGE = 120  # lines shown at once
TOGETHER = 10 * 60  # seconds in which things he looked at stand in one line
FOUND = 400  # characters shown of an answer from the web


class Trail:
    def __init__(self, resident):
        self.r, self.studio = resident, resident.studio
        self._log, self._read = (None, None, 0), threading.Lock()  # session, its log, read up to here

    # -- keeping it --------------------------------------------------------------------------------

    def _rows(self):
        return self.studio.store.tables.get(TABLE, {})

    def _keep(self, lines):
        with self.studio.store.transaction():
            rows = self._rows()
            old = sorted(rows, key=lambda k: rows[k]["at"])[:max(0, len(rows) + len(lines) - KEPT)]
            self.studio.store.commit({TABLE: {**dict.fromkeys(old), **{messaging.new_id("stp"): line for line in lines}}})

    def add(self, kind, what="", **more):
        """One step, now."""
        self._keep([{"kind": kind, "what": what, "at": self.r.clock(), **{k: v for k, v in more.items() if v}}])

    def looked(self, paths):
        """Files he opened. Those opened soon after one another stand together."""
        now = self.r.clock()
        with self.studio.store.transaction():
            rows = self._rows()
            last = max(rows, key=lambda k: rows[k]["at"], default=None)
            if last and rows[last]["kind"] == "looked" and now - rows[last]["at"] < TOGETHER:
                together = list(dict.fromkeys(rows[last]["paths"] + list(paths)))
                self.studio.store.commit({TABLE: {last: {**rows[last], "paths": together[:40]}}})
            else:
                self.add("looked", paths=list(paths)[:40])

    def hear(self):
        """Add what he wrote in his session since the last look."""
        agent = self.r.agent()
        if not agent or not (agent.get("session") or agent.get("flags")):
            return
        with self._read:
            session, path, end = self._log
            if path is None or session != agent["session"]:
                path, end = session_words.log(agent), 0
                self._log = (agent["session"] if path else None, path, end)
            if path is None:
                return
            words, end = session_words.read(path, end)
            newest = max((x["at"] for x in self._rows().values() if x["kind"] in ("said", "thinking")), default=0)
            self._log = (agent["session"], path, end)
            new = [w for w in words if w["at"] > newest]
            if new:
                self._keep(new[-KEPT:])

    # -- what the owner sees -----------------------------------------------------------------------

    def _made(self):
        """Each version of what he made, with the picture TAKAMA took of it then."""
        for name, files in self.r.keeper.kept().items():
            if name in ("memory.md", "taste.md") or name.startswith(resident_record.SHOTS):
                continue
            for i, f in enumerate(files):
                shot = f.with_name(f.name + ".png")
                here = resident_record.RECORD + "/" + f.parent.name + "/"
                yield {"kind": "made", "what": "" if i else "new", "path": FOLDER + "/" + name.replace(" · ", "/"), "version": here + f.name,
                       "picture": here + shot.name if shot.is_file() else None, "at": datetime.strptime(f.parent.name + f.name[:6], "%Y-%m-%d%H%M%S").timestamp()}

    def view(self, before=None):
        """``{"lines", "more"}``: the newest lines, or those before a time, oldest first."""
        try:
            self.hear()
        except OSError:
            pass
        me, lines = self.r.self.data(), list(self._rows().values())
        lines += self._made()
        lines += [{"kind": "asked", "what": a["question"], "expected": a.get("expected"), "found": a["found"][:FOUND], "at": a["at"]} for a in self.r.record()["asked"]]
        lines += [{"kind": "slept", "what": "", "night": night, "at": night["at"]} for night in self.r.mind.data()["log"]]
        lines += [{"kind": "changed", "what": c["after"], "before": c["before"], "because": c["because"], "undone": c["undone"], "at": c["at"]} for c in me["changes"]]
        lines += [{"kind": "note", "what": n["text"], "path": n["path"], "at": n["at"]} for n in self.r.notes.all()]
        lines += [{"kind": "reflected", "what": step["note"], "about": i["question"], "at": datetime.fromisoformat(step["at"]).timestamp()}
                  for i in self.r.questions() for step in i["steps"]]
        lines = sorted((x for x in lines if before is None or x["at"] < before), key=lambda x: x["at"])
        first = max(0, len(lines) - PAGE)
        while first and lines[first - 1]["at"] == lines[first]["at"]:
            first -= 1
        return {"lines": lines[first:], "more": first > 0}
