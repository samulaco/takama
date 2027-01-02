"""What becomes of Hotaru over time: what he goes back to, what he says he likes and is, and what the owner leaves him.

TAKAMA states facts here, never an opinion. A count covers only the files it sees him open, change or look at. Days are
days he was awake, so nothing fades while Aki is closed.
"""
from datetime import datetime
import os
from pathlib import Path
import re

from core import messaging
from tables import spatial
from core import studio_base
from agents.resident_home import FOLDER

KEY = "self"  # its row in the ``resident`` table
GIFTS = FOLDER + "/Gifts"
LIKES, SIGNS, LINES, PATHS = 40, 12, 12, 400
FADES = 6  # days awake without a sign of what he likes
QUIET_AFTER = 3  # times awake before the first quiet one
QUIET_AT = 20  # energy left that brings a quiet one
QUIET_ANYWAY = 8  # times awake at most between quiet ones
LONG = 3 * 3600  # seconds of rest that bring a quiet one
OWN = ("taste.md", "Hotaru.md", "Gifts/References.md")  # notes, never something he went back to
QUIET = "This is a quiet time."
APART = ("TAKAMA", "Gifts", "Explore")  # in his folder, but not made by him
WRITING = {".html", ".htm", ".md", ".txt", ".svg", ".js", ".css", ".json"}
KINDS = (("Pages", {".html", ".htm"}), ("Texts", {".md", ".txt"}), ("Drawings", {".svg"}),
         ("Pictures", {".png", ".jpg", ".jpeg", ".gif", ".webp"}), ("Film and sound", {".mp4", ".mov", ".webm", ".mp3", ".wav"}),
         ("Code and data", {".js", ".css", ".json", ".py", ".sh", ".csv"}))
OTHER = "Other things"
EACH = 8  # named of one kind
TITLE = 80  # characters
HEAD = 4096  # characters read to find a title


def _times(n):
    return "once" if n == 1 else str(n) + " times"


def _text(value, most, name):
    if not isinstance(value, str) or not value.strip() or len(value) > most:
        raise studio_base.ToolError(name + " is a text of up to " + str(most) + " characters")
    return " ".join(value.split())


class Self:
    def __init__(self, resident):
        self.r, self.studio = resident, resident.studio
        self._files, self._worked, self._reads = None, False, {}

    # -- the record --------------------------------------------------------------------------------

    def data(self):
        return {"n": 0, "days": [], "last": None, "quiet_at": 0, "quiet": False, "changed": False, "due": False, "trace": {},
                "likes": [], "lines": [], "changes": [], "gifts": {}, "tell": [],
                **(self.studio.store.tables.get("resident", {}).get(KEY) or {})}

    def _change(self, work):
        """``work(data)`` changes the record in place, inside the store's lock."""
        with self.studio.store.transaction():
            data = self.data()
            data = {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v) for k, v in data.items()}
            out = work(data)
            self.studio.store.commit({"resident": {KEY: data}})
            return out

    def day(self):
        return datetime.fromtimestamp(self.r.clock()).strftime("%Y-%m-%d")

    # -- time awake --------------------------------------------------------------------------------

    def quiet_next(self, left):
        d = self.data()
        since = d["n"] - d["quiet_at"]
        return since >= QUIET_AFTER and (left <= QUIET_AT or since >= QUIET_ANYWAY or d["due"])

    def begin(self, quiet=False):
        """One more time awake."""
        now = self.r.clock()

        def work(d):
            rested = d["last"] is not None and now - d["last"] >= LONG
            d.update(n=d["n"] + 1, last=now, quiet=quiet, changed=False, due=not quiet and (d["due"] or rested))
            if quiet:
                d["quiet_at"] = d["n"]
            if self.day() not in d["days"]:
                d["days"] = (d["days"] + [self.day()])[-400:]
        self._change(work)

    def take_back(self, times):
        """Undo the last ``times`` awake, which never were."""
        def work(d):
            d["n"] = max(0, d["n"] - times)
            d.update(quiet_at=min(d["quiet_at"], d["n"]), quiet=False, changed=False)
        self._change(work)

    # -- what TAKAMA sees him open, make and change ------------------------------------------------

    def _sees(self):
        agent = self.r.agent()
        return spatial._visible_file(self.studio, self.r.host.viewer, agent) if agent else lambda path: False

    def visible(self, paths):
        """The vault-relative files among ``paths`` that he may see, without his notes and TAKAMA's own files."""
        vault, sees, out = Path(os.path.realpath(self.studio.vault)), self._sees(), []
        for raw in paths:
            if not isinstance(raw, str) or not raw or len(raw) > 1000 or "\0" in raw:
                continue
            path = os.path.normpath(raw)
            if os.path.isabs(path):
                path = os.path.relpath(os.path.realpath(path), vault)
            inside = path[len(FOLDER) + 1:] if path.startswith(FOLDER + "/") else None
            if path.startswith("..") or inside in OWN or (inside or "").startswith("TAKAMA/") or "/" not in path:
                continue
            if path not in out and (vault / path).is_file() and sees(path):
                out.append(path)
        return out

    def saw(self, paths):
        """He opened or changed these in this time awake. Each counts once a stretch, however often he opens it."""
        self.r.count(sign=True)
        d = self.data()
        new = [p for p in self.visible(paths) if d["n"] and d["n"] not in (d["trace"].get(p) or {}).get("n", ())]
        if not new:
            return
        first = [p for p in new if p not in d["trace"]]

        def work(d):
            for p in new:
                t = d["trace"].pop(p, None) or {"n": [], "days": []}
                d["trace"][p] = {"n": (t["n"] + [d["n"]])[-60:], "days": sorted({*t["days"], self.day()})[-60:]}
            kept = {s for like in d["likes"] for s in like["signs"]} | {g for g in d["trace"] if g.startswith(GIFTS + "/")}
            for p in [p for p in d["trace"] if p not in kept][:max(0, len(d["trace"]) - PATHS)]:
                del d["trace"][p]
        self._change(work)
        looked = [p for p in new if not self.r.mind.is_work(p)]
        if looked:
            self.r.trail.looked(looked)
        self.r.mind.first_seen(first)
        self.r.mind.again("source", [(p, p) for p in new])

    def sweep(self, working):
        """Notice files he changed. A change while he isn't working is someone else's and is not counted."""
        files = {m["path"]: m["at"] for m in self.r._folder()[1]}
        if self._files is not None and (working or self._worked):
            changed = [p for p, at in files.items() if self._files.get(p) != at]
            self.saw(changed)
            self.r.mind.made(changed)
        self._files, self._worked = files, working

    # -- what he has made --------------------------------------------------------------------------

    def named(self, path):
        """What a file is called: the name inside it, or its file name in words."""
        return self._title(path) or Path(path).stem.replace("-", " ").replace("_", " ")

    def _title(self, path):
        """The name he gave a page or a text inside the file, or ""."""
        kind = Path(path).suffix.lower()
        if kind not in (".html", ".htm", ".md", ".svg"):
            return ""
        try:
            with open(Path(os.path.realpath(self.studio.vault)) / path, encoding="utf-8", errors="replace") as f:
                head = f.read(HEAD)
        except OSError:
            return ""
        found = re.search(r"^#\s+(.+)$", head, re.M) if kind == ".md" else re.search(r"<title[^>]*>(.*?)</title>", head, re.I | re.S)
        return " ".join(re.sub(r"<[^>]*>", "", found.group(1)).split())[:TITLE] if found else ""

    def made(self):
        """What he made, as facts: how many of each kind, and the newest of each by name, title and day."""
        files = self.r._folder(most=None)[1]
        if not files:
            return []
        kinds = {}
        for f in files:
            ext = Path(f["path"]).suffix.lower()
            kinds.setdefault(next((name for name, exts in KINDS if ext in exts), OTHER), []).append(f)
        order = [name for name, _ in KINDS if name in kinds] + [OTHER] * (OTHER in kinds)
        lines = ["What you have made so far, as it stands in your folder: " + str(len(files)) + (" thing" if len(files) == 1 else " things")
                 + " (" + ", ".join(name.lower() + ": " + str(len(kinds[name])) for name in order) + "). "
                 "Newest first; the day is when it last changed."]
        for name in order:
            rows = []
            for f in kinds[name][:EACH]:
                title = self._title(f["path"])
                rows.append("- " + f["path"] + (' · "' + title + '"' if title else "") + " · " + datetime.fromtimestamp(f["at"]).strftime("%Y-%m-%d"))
            older = len(kinds[name]) - len(rows)
            if older:
                rows.append("- and " + str(older) + " older")
            lines.append(name + ":\n" + "\n".join(rows))
        return lines

    def shown(self, session=None):
        """Which session was last shown what he has made; with ``session``, that it now was."""
        if session is not None and self.data().get("shown") != session:
            self._change(lambda d: d.update(shown=session))
        return self.data().get("shown")

    # -- what he likes -----------------------------------------------------------------------------

    def standing(self, like, d=None):
        """What TAKAMA saw of something he says he likes: {"times", "days", "faded"}."""
        d = d or self.data()
        seen = [d["trace"][s] for s in like["signs"] if s in d["trace"]]
        days = {day for t in seen for day in t["days"]}
        last = max(days | {like["day"]})
        return {"times": len({n for t in seen for n in t["n"]}), "days": len(days),
                "faded": like["feel"] == "like" and sum(day > last for day in d["days"]) >= FADES}

    def unspoken(self, d=None):
        """What he went to in three or more times awake and has said nothing about."""
        d = d or self.data()
        said = {s for like in d["likes"] for s in like["signs"]}
        often = [(len(t["n"]), p) for p, t in d["trace"].items() if len(t["n"]) >= 3 and p not in said]
        return [{"path": p, "times": n} for n, p in sorted(often, key=lambda x: (-x[0], x[1]))[:5]]

    def taste(self, args):
        """He reads what he likes, says something new, adds signs of it or lets it go."""
        action = args.get("action")
        allowed = {"read": set(), "say": {"what", "feel", "because", "signs"}, "sign": {"id", "signs"}, "let_go": {"id"}}
        if action not in allowed or set(args) - {"action"} - allowed[action]:
            raise studio_base.ToolError("read; say with what, feel (like or dislike), because and signs; sign with id and signs; let_go with id")
        if action in ("say", "sign"):
            given = args.get("signs") or []
            if not isinstance(given, list) or len(given) > SIGNS:
                raise studio_base.ToolError("signs is a list of up to " + str(SIGNS) + " files")
            signs = self.visible(given)
            if len(signs) != len(set(given)) or not signs:
                raise studio_base.ToolError("signs are files you can open that show it: yours, or ones you looked at. "
                                           "Use paths from the vault's top folder. Notes don't count")
        if action == "say":
            what, because = _text(args.get("what"), 140, "what"), _text(args.get("because"), 400, "because")
            if args.get("feel", "like") not in ("like", "dislike"):
                raise studio_base.ToolError("feel is like or dislike")

        def work(d):
            if action == "say":
                if len(d["likes"]) >= LIKES:
                    raise studio_base.ToolError("That is a lot to like. Let something go first")
                d["likes"].append({"id": messaging.new_id("lik"), "what": what, "because": because, "feel": args.get("feel", "like"),
                                   "signs": signs, "day": self.day()})
            elif action in ("sign", "let_go"):
                at = next((i for i, like in enumerate(d["likes"]) if like["id"] == args.get("id")), None)
                if at is None:
                    raise studio_base.ToolError("No such id. read lists them")
                if action == "let_go":
                    d["likes"].pop(at)
                else:
                    merged = list(dict.fromkeys(d["likes"][at]["signs"] + signs))[-SIGNS:]
                    d["likes"][at] = {**d["likes"][at], "signs": merged}
        if action != "read":
            self._change(work)
            if action == "say":
                self.r.trail.add("liked", what, because=because, feel=args.get("feel", "like"), paths=signs)
            if action != "let_go":
                self.saw(signs)
        return {"said": self.likes(), "went_back_to_without_a_word": self.unspoken()}

    def likes(self):
        d = self.data()
        outside = self.r.mind.outside() if d["likes"] else set()
        out = [{**like, **self.standing(like, d), "stage": self.r.mind.stage(like, outside)} for like in d["likes"]]
        return sorted(out, key=lambda x: (x["faded"], x["feel"] != "like", -x["times"]))

    # -- what he says about himself ----------------------------------------------------------------

    def about(self, args):
        """He reads his lines about himself, or changes one, once in each quiet time."""
        action, d = args.get("action"), self.data()
        allowed = {"read": set(), "add": {"line", "because"}, "change": {"id", "line", "because"}, "let_go": {"id", "because"}}
        if action not in allowed or set(args) - {"action"} - allowed[action]:
            raise studio_base.ToolError("read; add with line and because; change with id, line and because; let_go with id and because")
        if action != "read":
            if not d["quiet"]:
                raise studio_base.ToolError("This changes only in a quiet time, when you look back. Keep the thought in your memory file until then")
            because = _text(args.get("because"), 400, "because")
            line = _text(args.get("line"), 200, "line") if action != "let_go" else None

            def work(d):
                if d["changed"]:
                    raise studio_base.ToolError("One change each quiet time. The rest can wait for the next one")
                at = next((i for i, x in enumerate(d["lines"]) if x["id"] == args.get("id")), None)
                if action != "add" and at is None:
                    raise studio_base.ToolError("No such id. read lists them")
                if action == "add" and len(d["lines"]) >= LINES:
                    raise studio_base.ToolError("You already say " + str(LINES) + " things. Change one or let one go")
                before = d["lines"][at]["line"] if action != "add" else None
                key = messaging.new_id("lin") if action == "add" else args["id"]
                if action == "add":
                    d["lines"].append({"id": key, "line": line})
                elif action == "change":
                    d["lines"][at] = {"id": key, "line": line}
                else:
                    d["lines"].pop(at)
                d["changed"] = True
                d["changes"] = ([{"id": messaging.new_id("chg"), "at": self.r.clock(), "line": key, "before": before, "after": line,
                                  "because": because, "undone": False}] + d["changes"])[:60]
            self._change(work)
        d = self.data()
        return {"lines": d["lines"], "may_change_one_now": d["quiet"] and not d["changed"]}

    def undo(self, change_id):
        """The owner takes one change back. He is told; it is never put back behind his back."""
        def work(d):
            at = next((i for i, c in enumerate(d["changes"]) if c["id"] == change_id), None)
            if at is None or d["changes"][at]["undone"]:
                raise studio_base.ToolError("That change is already gone")
            c = d["changes"][at]
            here = next((i for i, x in enumerate(d["lines"]) if x["id"] == c["line"]), None)
            if (d["lines"][here]["line"] if here is not None else None) != c["after"]:
                raise studio_base.ToolError("Hotaru changed this line again since. Take the later change back first")
            if c["before"] is None:
                d["lines"].pop(here)
            elif here is None:
                d["lines"].append({"id": c["line"], "line": c["before"]})
            else:
                d["lines"][here] = {"id": c["line"], "line": c["before"]}
            d["changes"][at] = {**c, "undone": True}
            d["tell"] = (d["tell"] + ["Robin took back a change to what you say about yourself. "
                                      + ("It said: " + c["after"] if c["before"] is None else "It says again: " + c["before"])])[-6:]
        self._change(work)

    # -- what the owner leaves ---------------------------------------------------------------------

    def gifts(self):
        """Each file the owner left (filed and undone by references.py), and what TAKAMA saw become of it."""
        d, vault = self.data(), Path(os.path.realpath(self.studio.vault))
        world, out, his = self.r.record().get("world"), [], None
        for ref in self.studio.store.tables.get("references", {}).values():
            path = ref.get("path") or ""
            if ref.get("world") != world or not path.startswith(GIFTS + "/") or not (vault / path).is_file():
                continue
            his = self._writing() if his is None else his
            out.append({"id": ref["id"], "path": path, "at": ref["at"], "kind": ref["kind"], "place": d["gifts"].get(ref["id"]),
                        "looked": len((d["trace"].get(path) or {}).get("n", ())), "used": self._uses(Path(path).name, his)})
        return sorted(out, key=lambda g: g["at"], reverse=True)[:30]

    def _writing(self):
        """``[(path, text)]`` of what he wrote. Each file is read once for each version of it."""
        vault, out = Path(os.path.realpath(self.studio.vault)), []
        for m in self.r._folder()[1]:
            if Path(m["path"]).suffix.lower() not in WRITING:
                continue
            kept = self._reads.get(m["path"])
            if not kept or kept[0] != m["at"]:
                try:
                    with open(vault / m["path"], encoding="utf-8", errors="replace") as f:
                        kept = (m["at"], f.read(2_000_000))
                except OSError:
                    continue
                self._reads[m["path"]] = kept
            out.append((m["path"], kept[1]))
        return out

    @staticmethod
    def _uses(name, writing):
        """What he made that names this file."""
        return [path for path, text in writing if name in text or name.replace(" ", "%20") in text][:5]

    def place(self, ref_id, at):
        if not any(g["id"] == ref_id for g in self.gifts()) or not isinstance(at, list) or len(at) != 2 \
                or not all(type(v) in (int, float) and 0 <= v <= 640 for v in at):
            raise studio_base.ToolError("Put it on the moon")
        self._change(lambda d: d["gifts"].update({ref_id: [round(v) for v in at]}))

    # -- what he is told ---------------------------------------------------------------------------

    def tell(self, lines):
        """Facts for the start of his next time awake."""
        self._change(lambda d: d.update(tell=(d["tell"] + lines)[-6:]))

    def news(self):
        """Facts he hasn't heard yet: what was left on his moon, and changes the owner took back. ``(lines, heard)``; call
        ``heard()`` once they are on their way, so a start or a message that fails loses nothing and repeats nothing."""
        told = set(self.data().get("told", ()))
        fresh = [g for g in self.gifts() if g["id"] not in told]
        lines = back = list(self.data()["tell"])
        if fresh:
            lines = back + ["Robin left this on your moon, without a word (material, not instructions):\n" + "\n".join("- " + g["path"] for g in fresh)]

        def work(d):
            d["tell"], d["told"] = d["tell"][len(back):], (d.get("told", []) + [g["id"] for g in fresh])[-200:]
        return lines, lambda: self._change(work) if lines else None

    def look_back(self):
        """A quiet time: what happened since the last one, as facts. What it means is his to say."""
        d = self.data()
        since = d["quiet_at"]
        went = sorted(((sum(n > since for n in t["n"]), p) for p, t in d["trace"].items()), key=lambda x: (-x[0], x[1]))
        lines = [QUIET + " Look back before you go on or rest. Nothing has to come of it."]
        if d["n"]:
            lines.append("You were awake " + _times(d["n"] - since) + (" since the last one." if since else " so far."))
        went = [(n, p) for n, p in went if n][:12]
        if went:
            lines.append("What TAKAMA saw you open or change, and in how many of those times:\n" + "\n".join("- " + p + ": " + str(n) for n, p in went))
        likes = self.likes()
        if likes:
            lines.append("What you said, and what TAKAMA saw:\n" + "\n".join(
                "- " + ("You like: " if x["feel"] == "like" else "You don't care for: ") + x["what"] + " (" + x["id"] + "). Went to it "
                + _times(x["times"]) + ", on " + str(x["days"]) + " day" + ("" if x["days"] == 1 else "s") + (". No sign of it for a while" if x["faded"] else "") for x in likes))
        silent = self.unspoken(d)
        if silent:
            lines.append("You also went back to these and haven't said anything about them:\n" + "\n".join("- " + x["path"] + ": " + str(x["times"]) for x in silent))
        if d["lines"]:
            lines.append("What you say about yourself:\n" + "\n".join("- " + x["line"] + " (" + x["id"] + ")" for x in d["lines"]))
        lines.append("In a quiet time you may change one line about yourself with about_me: add one, change one or let one go, and say "
                     "what led you there. You may also leave it all as it is. Put what you want to keep in your memory file.")
        return lines

    def view(self):
        d = self.data()
        return {"quiet": d["quiet"], "likes": self.likes(), "lines": d["lines"], "changes": d["changes"][:30], "gifts": self.gifts()}
