"""Hotaru's mind between one thing and the next: four needs, boredom, interests, the few thoughts he holds, and sleep.

Needs go from 0 to 100: each time awake lowers all four, and only things that happened raise them. Boredom rises when he goes
back to the same thing within a day and falls when he sleeps. An interest grows with the days he came back. Sleep is a
script, not a model; it sorts his thoughts and deletes none. All of it reaches him as facts. What he does with them is his.
"""
from collections import Counter
from datetime import datetime
import os
from pathlib import Path
import random
import re

from tables import commons
from core import messaging
from tables import spatial
from core import studio_base
from agents.resident_home import AGENT, FOLDER

ROW = "mind"  # its row in the ``resident`` table
NEEDS = ("discovery", "surprise", "range", "social")
START, DRIFT, GAIN, LOW = 80, 20, 60, 35
RECENT = 8  # past sources that make the same one count less
ROOM = {"tired": 2, "inspired": 4}
ROOMY = 3
NAP, SLEEP = 20 * 60, 3 * 3600  # seconds: clears his mind, sorts his memory
TIRED = 35  # energy left
LONG_DAY = 10  # times awake since a long sleep
LASTS = 3  # times awake a way of waking lasts
FADES = 6  # days awake before a waiting thought fades
WORN = 3  # uses before it counts as a return
BORES, MOST = 15, 20  # what going back once adds to boredom, and the most one time awake adds
BORED = 60  # boredom that shows in how he is
FULL = 5  # separate days that fill an interest
SHOWN = 8  # interests and repeated things named
PAIR = {"nap": .25, "sleep": .7}  # chance that two things come together
THOUGHTS, KEPT, SAID = 40, 60, 240
TRAIL = {"keep": "kept", "take": "took", "put_down": "waits", "done": "done", "surprised": "surprised"}  # their names in his line of thought
SAY = {"discovery": ("opened something new to you", "Opening something he hasn't seen"),
       "surprise": ("found something other than you expected", "Guessing before he looks, and being wrong"),
       "range": ("made something in a different form", "Making something in another form"),
       "social": ("heard from someone, or answered them", "Words from someone, or his to them")}
FORMS = (("sound", r"AudioContext|<audio|OscillatorNode"), ("3D", r"webgl|THREE\."),
         ("a tool or something to touch", r"<input|<button|<select|pointerdown|onclick|addEventListener\(['\"](?:click|key)"),
         ("moving pictures", r"requestAnimationFrame|@keyframes|<animate|\.animate\("))
KINDS = {".md": "writing", ".txt": "writing", ".svg": "a drawing", ".png": "a picture", ".jpg": "a picture", ".jpeg": "a picture",
         ".webp": "a picture", ".gif": "moving pictures", ".mp4": "film", ".mov": "film", ".webm": "film", ".mp3": "sound", ".wav": "sound"}
PLAIN = set("about after again before being between does down even from have how into just keep like made make more most much only "
            "other over page same some something still study take than that their them then there these they thing things this those "
            "through what when where which while will with without your hotaru moon".split())


def words(text):
    return {w for w in re.findall(r"[a-zà-ÿ]{4,}", text.lower()) if w not in PLAIN}


def alike(a, b):
    a, b = words(a), words(b)
    return bool(a and b) and len(a & b) / len(a | b) >= .6


def last_time(need, n, last):
    """When a need was last met, as a sentence about what TAKAMA saw."""
    if last is None:
        return "TAKAMA hasn't seen yet that you " + SAY[need][0]
    n -= last["n"]
    return "You last " + SAY[need][0] + " " + ("this time" if n <= 0 else "one time awake ago" if n == 1 else str(n) + " times awake ago")


def _local(at):
    """The day, on this Mac, of an ISO time."""
    return datetime.fromisoformat(at).astimezone().strftime("%Y-%m-%d")


def _text(value, most, name):
    if not isinstance(value, str) or not value.strip() or len(value) > most:
        raise studio_base.ToolError(name + " is a text of up to " + str(most) + " characters")
    return " ".join(value.split())


class Mind:
    def __init__(self, resident, rng=None):
        self.r, self.studio, self.rng = resident, resident.studio, rng or random.Random()
        self._up = 0.0  # when he was last seen working

    # -- the record --------------------------------------------------------------------------------

    def data(self):
        kept = {k: v for k, v in (self.studio.store.tables.get("resident", {}).get(ROW) or {}).items() if k != "aside"}
        for key in ("needs", "last", "recent"):
            if "company" in kept.get(key, ()):  # the name an older record has for ``social``
                kept[key] = {"social" if k == "company" else k: v for k, v in kept[key].items()}
        return {"needs": dict.fromkeys(NEEDS, START), "last": {}, "recent": {}, "thoughts": [], "going": None, "rest": None, "mood": None,
                "bored": 0, "same": {}, "slept": None, "heard": None, "log": [], "forms": {}, **kept}

    def _change(self, work):
        with self.studio.store.transaction():
            m = self.data()
            m = {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v) for k, v in m.items()}
            out = work(m)
            self.studio.store.commit({"resident": {ROW: m}})
            return out

    def n(self):
        return self.r.self.data()["n"]

    # -- needs -------------------------------------------------------------------------------------

    def _met(self, m, need, source, what, gain=GAIN, counts=True, n=None):
        """Something real met a need. The same source again within the last few raises it less, and isn't new."""
        again = m["recent"].get(need, []).count(source)
        m["needs"] = {**m["needs"], need: min(100, round(m["needs"][need] + gain / (1 + again) ** 2))}
        m["recent"][need] = (m["recent"].get(need, []) + [source])[-RECENT:]
        if counts and not again:
            m["last"][need] = {"n": self.n() if n is None else n, "what": what[:SAID]}

    def first_seen(self, paths):
        """Files he opened that TAKAMA had never seen him open. What is his own is not a discovery; a gift is social."""
        gifts = [p for p in paths if p.startswith(FOLDER + "/Gifts/")]
        new = [p for p in paths if not p.startswith(FOLDER + "/")]
        if not gifts and not new:
            return

        def work(m):
            for place in dict.fromkeys("/".join(p.split("/")[:2]) for p in new):
                what = next(p for p in new if p.startswith(place))
                self._met(m, "discovery", place, what, counts=False)
                m["last"]["discovery"] = {"n": self.n(), "what": what}
            if gifts:
                self._met(m, "social", "Robin", gifts[0])
        self._change(work)

    def found(self, question):
        """An answer from the web: the only place where he meets something new while he reads his own folder alone."""
        self._change(lambda m: self._met(m, "discovery", question, question))

    def made(self, paths):
        """Things he made or changed in this time awake. Each form counts once a time, however often he saves."""
        found = {self.form(p): p for p in paths if self.is_work(p)}
        n, before = self.n(), self.data()["forms"]
        new = {f: p for f, p in found.items() if before.get("n") != n or f not in before["of"]}
        if not new:
            return

        def work(m):
            for form, path in new.items():
                self._met(m, "range", form, form + ": " + path)
            m["forms"] = {"n": n, "of": (before["of"] if before.get("n") == n else []) + list(new)}
        self._change(work)
        self.again("form", [(form, form) for form in new])

    def is_work(self, path):
        """Whether a file in his folder is something he made, not a note, a gift or a screenshot."""
        inside = path[len(FOLDER) + 1:] if path.startswith(FOLDER + "/") else ""
        return bool(inside) and inside not in ("taste.md", "Hotaru.md") and not inside.startswith(("Gifts/", "TAKAMA/", "Explore/", "WIP/Screens/"))

    def _read(self, path, most=400_000):
        try:
            with open(Path(os.path.realpath(self.studio.vault)) / path, encoding="utf-8", errors="replace") as f:
                return f.read(most)
        except OSError:
            return ""

    def form(self, path):
        """What kind of thing a file is, from what is in it."""
        kind = Path(path).suffix.lower()
        if kind in (".html", ".htm"):
            text = self._read(path)
            return next((name for name, sign in FORMS if re.search(sign, text, re.I)), "a still page")
        return KINDS.get(kind, "something else")

    def guessed(self, question):
        """He said what he expected before looking. It counts a little; being wrong counts more, and only he can say."""
        self._change(lambda m: (self._met(m, "surprise", "guess", question, gain=GAIN / 3, counts=False),
                                m.update(guess={"n": self.n(), "question": question})))

    def _heard(self, m, n):
        """The owner wrote to him, someone answered his work, or he answered theirs, since TAKAMA last looked. The first
        look only remembers where to begin."""
        since = m["heard"]
        seen = [(e["at"], "Robin", "Robin wrote to you") for e in self.r._room_entries() if e.get("from") == studio_base.ROBIN]
        for piece in commons._all(self.studio.store.tables).values():
            seen += [(a["at"], a["by"] if piece["by"] == AGENT else piece["by"], piece["title"]) for a in piece["replies"]
                     if (piece["by"] == AGENT) != (a["by"] == AGENT)]
        seen = sorted((x for x in seen if since is None or x[0] > since), key=lambda x: x[0])
        for _at, who, what in seen[-6:] if since is not None else ():
            self._met(m, "social", who, what, n=n)
        m["heard"] = seen[-1][0] if seen else since or ""

    # -- going back --------------------------------------------------------------------------------

    def again(self, kind, things):
        """He went to these: ``[(key, what)]`` of one kind (``source``, ``form`` or ``question``). Each counts once in a time
        awake. Going back within the day bores him; the first visit of a day never does."""
        n, day = self.n(), self.r.self.day()
        if not n or not things:
            return

        def work(m):
            same = m["same"] if m["same"].get("day") == day else {"day": day, "of": [], "rose": [n, 0]}
            of, rose = [dict(x) for x in same["of"]], same["rose"][1] if same["rose"][0] == n else 0
            for key, what in things:
                old = next((x for x in of if x["kind"] == kind and (x["key"] == key or kind == "question" and alike(x["what"], what))), None)
                if old is None:
                    of.append({"kind": kind, "key": key, "what": what[:SAID], "n": n, "times": 1})
                elif old["n"] != n:
                    old.update(n=n, times=old["times"] + 1)
                    rise = min(BORES, MOST - rose)
                    rose += rise
                    m["bored"] = min(100, m["bored"] + rise)
            m["same"] = {"day": day, "of": of[-200:], "rose": [n, rose]}
        self._change(work)

    def repeated(self, m=None):
        """What he went back to today, the most often first."""
        m = m or self.data()
        of = m["same"].get("of", ()) if m["same"].get("day") == self.r.self.day() else ()
        return sorted((x for x in of if x["times"] > 1), key=lambda x: (-x["times"], -x["n"]))[:SHOWN]

    def interests(self):
        """What he came back to on separate days, the most days first: something he likes, a question, something he looked up
        or a file. One long afternoon is one day."""
        d, found = self.r.self.data(), []

        def add(kind, what, days, path=None):
            if len(days) > 1:
                last = max(days)
                found.append({"kind": kind, "what": what, "days": len(days), "last": last, "path": path, "level": min(100, round(100 * len(days) / FULL)),
                              "faded": sum(day > last for day in d["days"]) >= FADES})
        liked = set()
        for like in d["likes"]:
            if like["feel"] == "like":
                seen = [s for s in like["signs"] if s in d["trace"]]
                liked.update(like["signs"])
                add("like", like["what"], {day for s in seen for day in d["trace"][s]["days"]}, seen[-1] if seen else None)
        for i in self._questions():
            add("question", i["question"], {_local(step["at"]) for step in i["steps"]})
        asked = []
        for a in reversed(self.r.record()["asked"]):
            day = datetime.fromtimestamp(a["at"]).strftime("%Y-%m-%d")
            group = next((g for g in asked if alike(g[0], a["question"])), None)
            if group is None:
                asked.append((a["question"], {day}))
            else:
                group[1].add(day)
        for question, days in asked:
            add("asked", question, days)
        for path, seen in d["trace"].items():
            if path not in liked:
                add("file", path, set(seen["days"]), path)
        out = sorted(found, key=lambda x: (x["faded"], -x["days"], x["what"]))[:SHOWN]
        return [{**x, "what": self.r.self.named(x["path"])} if x["kind"] == "file" else x for x in out]

    def low(self, m=None):
        m = m or self.data()
        return sorted((k for k in NEEDS if m["needs"][k] <= LOW), key=lambda k: m["needs"][k])

    def stage(self, like, outside):
        """How far something he likes has come: he said it, he practises it, or it is among the files in use elsewhere."""
        if like["feel"] != "like":
            return None
        own = [s for s in like["signs"] if self.is_work(s)]
        if set(own) & outside:
            return "out"
        return "hobby" if len(own) >= 3 and len({self.form(p) for p in own}) >= 2 else "interest"

    def outside(self):
        """Files of his that stand on another project's canvas."""
        t, home = self.studio.store.tables, self.r.record().get("world")
        boards = t.get("space_boards", {})
        return {node["path"] for key, rev in t.get("space_heads", {}).items() if (boards.get(key) or {}).get("world", key) != home
                for node in spatial._board(t, key, rev) if str(node.get("path") or "").startswith(FOLDER + "/")}

    # -- one more time awake -----------------------------------------------------------------------

    def begin(self, energy):
        """Begin a new time awake, before he is told anything. ``energy`` is what is left, 0 to 100."""
        def work(m):
            n = self.n() + 1
            if not m["recent"].get("range"):
                m["recent"]["range"] = [self.form(f["path"]) for f in self.r._folder(most=RECENT)[1]][::-1]
            m["needs"] = {k: max(0, m["needs"][k] - DRIFT) for k in NEEDS}
            self._heard(m, n)
            m["slept"] = n - 1 if m["slept"] is None else m["slept"]
            rest = m["rest"] if m["rest"] and not m["rest"].get("told") else None
            m["mood"] = self._woke(m, n, energy, rest)
            if rest:
                m["rest"] = {**rest, "told": n}
            self._fit(m)
        self._change(work)

    def take_back(self, times):
        """Undo the last ``times`` awake, which never were."""
        n = self.n()

        def work(m):
            m["needs"] = {k: max(v, min(START, v + DRIFT * times)) for k, v in m["needs"].items()}
            m["last"] = {k: {**v, "n": min(v["n"], n)} for k, v in m["last"].items()}
            m.update(mood=None, rest=None, slept=None if m["slept"] is None else min(m["slept"], n))
        self._change(work)

    def _woke(self, m, n, energy, rest):
        """How he is, and why. Each has a cause that can be looked up."""
        if energy <= TIRED:
            return {"is": "tired", "why": str(energy) + "% of your energy is left", "n": n}
        if n - m["slept"] > LONG_DAY and not (rest and rest["kind"] == "sleep"):
            return {"is": "tired", "why": "you have been awake " + str(n - m["slept"]) + " times since a long sleep", "n": n}
        if m["bored"] >= BORED:
            back = next(iter(self.repeated(m)), None)
            what = back and (self.r.self.named(back["what"]) if back["kind"] == "source" else "“" + back["what"] + "”" if back["kind"] == "question" else back["what"])
            return {"is": "bored", "why": "you went back to " + what + " in " + str(back["times"]) + " times awake today" if back
                    else "you went back to the same things a lot", "n": n}
        if rest and rest.get("pair"):
            return {"is": "inspired", "why": "two things came together while you slept", "n": n}
        low = self.low(m)
        if rest and low:
            said = last_time(low[0], n, m["last"].get(low[0]))
            return {"is": "restless", "why": said if said.startswith("TAKAMA") else said[0].lower() + said[1:], "n": n}
        if rest:
            return {"is": "rested", "why": "you slept long" if rest["kind"] == "sleep" else "a short rest cleared your mind", "n": n}
        old = m["mood"]
        return old if old and old["is"] not in ("tired", "bored") and n - old["n"] < LASTS else None

    def room(self, m=None):
        return ROOM.get(((m or self.data())["mood"] or {}).get("is"), ROOMY)

    def _fit(self, m):
        """What he holds beyond his room goes back to waiting, oldest first."""
        held = [t for t in m["thoughts"] if t["state"] == "held"]
        over = {t["id"] for t in sorted(held, key=lambda t: t["n"])[:max(0, len(held) - self.room(m))]}
        m["thoughts"] = [{**t, "state": "waiting"} if t["id"] in over else t for t in m["thoughts"]]
        return len(over)

    # -- sleep -------------------------------------------------------------------------------------

    def doze(self, now, busy):
        """Clear his mind once in each rest, and sort it once more when the rest becomes long. Called every few seconds."""
        if busy:
            self._up = now
            return None
        me = self.r.self.data()
        if not me["n"]:
            return None
        gap, done = now - max(self._up, me["last"] or 0), self.data()["rest"] or {}
        kind = "sleep" if gap >= SLEEP else "nap" if gap >= NAP else None
        if kind is None or done.get("n") == me["n"] and (done["kind"] == "sleep" or kind == "nap"):
            return None
        memory = self._memory(now) if kind == "sleep" else None
        return self._change(lambda m: self._sleep(m, me, kind, now, memory))

    def _sleep(self, m, me, kind, now, memory):
        """One rest. A nap halves boredom and a long sleep ends it. A long one also joins thoughts that say the same (the
        later wording, the first one's day) and lets old ones fade."""
        first = m["rest"] if m["rest"] and m["rest"]["n"] == me["n"] else {}
        night = {"kind": kind, "at": now, "n": me["n"], "cleared": first.get("cleared", 0) + sum(t["state"] == "held" for t in m["thoughts"]),
                 "joined": 0, "faded": 0, "memory": memory, "pair": first.get("pair")}
        before, m["bored"] = m["bored"], m["bored"] // 2 if kind == "nap" else 0
        night["bored"] = [first["bored"][0] if first.get("bored") else before, m["bored"]]
        m["thoughts"] = [{**t, "state": "waiting"} if t["state"] == "held" else t for t in m["thoughts"]]
        if kind == "sleep":
            out = []
            for t in m["thoughts"]:
                twin = next((i for i, o in enumerate(out) if t["state"] == o["state"] == "waiting" and alike(o["what"], t["what"])), None)
                if twin is None:
                    out.append(t)
                else:
                    out[twin] = {**t, "day": out[twin]["day"], "taken": out[twin]["taken"] + t["taken"],
                                 "also": (out[twin].get("also", []) + [out[twin]["what"]])[-4:]}
                    night["joined"] += 1
            for i, t in enumerate(out):
                if t["state"] == "waiting" and sum(day > t["touched"] for day in me["days"]) >= FADES:
                    out[i] = {**t, "state": "faded"}
                    night["faded"] += 1
            m["thoughts"] = out
            m["slept"] = me["n"]
        if not night["pair"] and self.rng.random() < PAIR[kind]:
            night["pair"] = self._pair(m, me)
        m["rest"] = night
        m["log"] = [night] + [x for x in m["log"] if x["n"] != me["n"]][:29]
        return night

    def _pair(self, m, me):
        """Two things he knows that lie far apart, by chance: something he saw, and a thought or something of his own."""
        seen = [p for p in me["trace"] if not p.startswith(FOLDER + "/") or p.startswith(FOLDER + "/Gifts/")]
        his = [t["what"] for t in m["thoughts"] if t["state"] in ("waiting", "faded")]
        his += [f["path"] for f in self.r._folder(most=30)[1]] if not his else []
        if not seen or not his:
            return None
        used = [x["pair"] for x in m["log"] if x.get("pair")]
        a, b = self.rng.choice(seen), self.rng.choice(his)
        return None if [a, b] in used else [a, b]

    def _memory(self, now):
        """A copy of his memory file as it was when he fell asleep, kept with the versions of everything he made."""
        text = self._read((self.r.agent() or {}).get("handoff") or FOLDER + "/TAKAMA/handoff.md", 1_000_000)
        if not text.strip():
            return None
        root, at = self.r.keeper.root(), datetime.fromtimestamp(now)
        before = self.r.keeper.kept().get("memory.md", [])
        if not before or before[-1].read_text(encoding="utf-8", errors="replace") != text:
            copy = root / at.strftime("%Y-%m-%d") / (at.strftime("%H%M%S") + " memory.md")
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_text(text, encoding="utf-8")
            self.r.keeper.write()
        return {"lines": len(text.splitlines())}

    # -- what keeps coming back --------------------------------------------------------------------

    def _questions(self):
        return [i for i in self.r.questions() if i["status"] == "active"]

    def returns(self, m=None):
        """The words and the form that keep coming back in what he made and thinks about: {"words", "form", "of"}."""
        m = m or self.data()
        files = [f["path"] for f in self.r._folder(most=RECENT)[1]]
        said = [self.r.self._title(p) or Path(p).stem.replace("-", " ") for p in files]
        said += [i["question"] for i in self._questions()] + [t["what"] for t in m["thoughts"] if t["state"] in ("held", "waiting")]
        count = Counter(w for text in said for w in words(text))
        often = [(w, c) for w, c in count.most_common(3) if c >= WORN and c * 4 >= len(said)]
        form = Counter(self.form(p) for p in files).most_common(1)
        return {"words": often, "of": len(said), "form": form[0] if form and form[0][1] >= WORN and form[0][1] * 2 > len(files) else None,
                "files": len(files)}

    @staticmethod
    def _returns_said(back):
        out = []
        if back["words"]:
            out.append("; ".join('"' + w + '" is in ' + str(c) for w, c in back["words"]) + " of the last " + str(back["of"]) + " titles, questions and thoughts")
        if back["form"]:
            out.append(str(back["form"][1]) + " of the last " + str(back["files"]) + " things you made are " + back["form"][0])
        return "What keeps coming back: " + ". ".join(out) + "." if out else ""

    @staticmethod
    def waiting(m, back):
        """Waiting thoughts in the order he meets them: the least like what keeps coming back first, then the untouched."""
        worn = {w for w, _ in back["words"]}
        out = [t for t in m["thoughts"] if t["state"] == "waiting"]
        return sorted(out, key=lambda t: (len(words(t["what"]) & worn), t["taken"], -t["n"]))

    # -- what he is told ---------------------------------------------------------------------------

    def around(self):
        """How many things from outside he is shown: fewer when he is tired, more when he is restless or bored."""
        mood = (self.data()["mood"] or {}).get("is")
        return 2 if mood == "tired" else 7 if mood in ("restless", "bored") else 5

    def fresh(self, items):
        """Things around him that he hasn't opened, places he hasn't been to lately first, pictures before the rest."""
        m, trace = self.data(), self.r.self.data()["trace"]
        been = Counter(m["recent"].get("discovery", []))
        new = [f for f in items if f["path"] not in trace]
        return sorted(new, key=lambda f: (been["/".join(f["path"].split("/")[:2])], Path(f["path"]).suffix.lower() not in spatial.STILLS)) or items

    def told(self, quiet=False):
        """``(how he woke, what he holds and lacks)``, each as lines of fact."""
        m, n, lines = self.data(), self.n() + 1, []
        rest = m["rest"] if m["rest"] and m["rest"].get("told") == n else None
        if m["mood"] and m["mood"]["n"] == n:
            lines.append("You " + ("are" if m["mood"]["is"] in ("tired", "bored") and not rest else "woke up") + " " + m["mood"]["is"] + ": " + m["mood"]["why"] + ".")
        if rest:
            did = [str(rest[k]) + " " + said for k, said in (("cleared", "put down"), ("joined", "joined with one like it"), ("faded", "faded")) if rest[k]]
            if did:
                lines.append("While you slept, your thoughts were sorted: " + ", ".join(did) + ". Nothing was thrown away.")
            if rest["pair"]:
                lines.append("These two ended up beside each other, by chance:\n- " + "\n- ".join(rest["pair"]))
            if rest["memory"]:
                lines.append("Your memory file is " + str(rest["memory"]["lines"]) + " lines long. A copy from before you slept is kept, so "
                             "this is a good moment to sort it: what still matters stays, the rest can go.")
        woke, lines = lines, []
        held = [t for t in m["thoughts"] if t["state"] == "held"]
        back = self.returns(m)
        wait = self.waiting(m, back)
        if held:
            lines.append("On your mind (room for " + str(self.room(m)) + "):\n" + "\n".join("- " + t["what"] + " (" + t["id"] + ")" for t in held))
        if wait:
            lines.append("Waiting, " + str(len(wait)) + " in all:\n" + "\n".join("- " + t["what"] + " (" + t["id"] + "), since " + t["day"] for t in wait[:3]))
        low = self.low(m)
        if low:
            lines.append("What is low in you:\n" + "\n".join("- " + k.capitalize() + ". " + last_time(k, n, m["last"].get(k)) + "." for k in low))
        if m["bored"] > LOW:
            lines.append("Boredom is at " + str(m["bored"]) + " of 100. It falls when you sleep. What you went back to today, in how many times awake:\n"
                         + "\n".join("- " + x["what"] + ": " + str(x["times"]) for x in self.repeated(m)[:5]))
        grown = [x for x in self.interests() if not x["faded"]] if rest or quiet else []
        if grown:
            lines.append("What you came back to on separate days:\n" + "\n".join("- " + x["what"] + ": " + str(x["days"]) + " days, last on " + x["last"] for x in grown[:5]))
        said = self._returns_said(back) if rest or quiet else ""
        if said:
            lines.append(said)
        return woke, lines

    # -- his tool ----------------------------------------------------------------------------------

    def tool(self, args):
        """He reads his thoughts, keeps, takes, puts down or finishes one, or says a finding surprised him."""
        action = args.get("action")
        allowed = {"read": set(), "keep": {"what"}, "take": {"id", "what", "because"}, "put_down": {"id"}, "done": {"id"}, "surprised": {"what"}}
        if action not in allowed or set(args) - {"action"} - allowed[action]:
            raise studio_base.ToolError("read; keep with what; take with id or what, and because; put_down with id; done with id; surprised with what")

        def work(m):
            n, day = self.n(), self.r.self.day()
            at = next((i for i, t in enumerate(m["thoughts"]) if t["id"] == args.get("id") and t["state"] != "done"), None)
            if "id" in args and at is None:
                raise studio_base.ToolError("No such id. read lists them")
            if action in ("put_down", "done") and at is None or action == "take" and ("id" in args) == ("what" in args):
                raise studio_base.ToolError("Say which: " + ("an id from read, or what if it is new" if action == "take" else "an id from read"))
            if action == "surprised":
                guess = m.get("guess") or {}
                if guess.get("n") != n:
                    raise studio_base.ToolError("That is for after a guess: ask research with expect first, then say what was different")
                what = _text(args.get("what"), SAID, "what")
                m["guess"] = None
                m["needs"] = {**m["needs"], "surprise": min(100, m["needs"]["surprise"] + GAIN)}
                m["last"]["surprise"] = {"n": n, "what": what}
                return {"what": what}
            if at is None:
                what = _text(args.get("what"), SAID, "what")
                if sum(t["state"] in ("held", "waiting") for t in m["thoughts"]) >= THOUGHTS:
                    raise studio_base.ToolError("That is a lot to carry. Finish one first, with done")
                done = [t["id"] for t in m["thoughts"] if t["state"] in ("done", "faded")]
                old = set(done[:max(0, len(done) - KEPT)])
                m["thoughts"] = [t for t in m["thoughts"] if t["id"] not in old]
                at = len(m["thoughts"])
                m["thoughts"].append({"id": messaging.new_id("tho"), "what": what, "day": day, "touched": day, "n": n, "taken": 0, "state": "waiting"})
            t = m["thoughts"][at]
            if action == "take":
                because = _text(args.get("because"), SAID, "because")
                if t["state"] != "held" and sum(x["state"] == "held" for x in m["thoughts"]) >= self.room(m):
                    raise studio_base.ToolError("You have room for " + str(self.room(m)) + " now. Put one down first; it waits for you")
                m["thoughts"][at] = {**t, "state": "held", "touched": day, "n": n, "taken": t["taken"] + 1}
                m["going"] = {"id": t["id"], "what": t["what"], "because": because, "at": self.r.clock()}
            elif action in ("put_down", "done"):
                m["thoughts"][at] = {**t, "state": "waiting" if action == "put_down" else "done", "touched": day, "n": n}
            return t
        if action != "read":
            thought = self._change(work)
            self.r.trail.add(TRAIL[action], thought["what"], because=" ".join(args["because"].split()) if action == "take" else None)
            if action == "take":
                self.again("question", [(thought["id"], thought["what"])])
        m = self.data()
        brief = lambda ts: [{k: t[k] for k in ("id", "what", "day")} for t in ts]
        return {"on_your_mind": brief(t for t in m["thoughts"] if t["state"] == "held"), "room": self.room(m), "waiting": brief(self.waiting(m, self.returns(m))),
                "faded": brief(t for t in m["thoughts"] if t["state"] == "faded"), "needs": m["needs"], "boredom": m["bored"], "went_back_to_today": [{k: x[k] for k in ("what", "times")} for x in self.repeated(m)],
                "interests": [{k: x[k] for k in ("what", "days", "last")} for x in self.interests()]}

    # -- what the owner sees -----------------------------------------------------------------------

    def view(self):
        m, n = self.data(), self.n()
        back = self.returns(m)
        brief = lambda ts: [{k: t.get(k) for k in ("id", "what", "day", "taken", "also")} for t in ts]
        pick = lambda state: brief(t for t in m["thoughts"] if t["state"] == state)
        going = m["going"] if m["going"] and any(t["id"] == m["going"]["id"] and t["state"] == "held" for t in m["thoughts"]) else None
        return {"mind": {"n": n, "needs": [{"id": k, "level": m["needs"][k], "low": m["needs"][k] <= LOW, "by": SAY[k][1], "last": m["last"].get(k),
                                    "ago": None if not m["last"].get(k) else n - m["last"][k]["n"]} for k in NEEDS],
                         "room": self.room(m), "held": pick("held"), "waiting": brief(self.waiting(m, back)),
                         "faded": pick("faded")[::-1], "done": pick("done")[::-1], "going": going, "mood": m["mood"], "nights": m["log"][:10],
                         "bored": {"level": m["bored"], "of": [{k: x[k] for k in ("kind", "key", "what", "times")} for x in self.repeated(m)]},
                         "interests": self.interests(), "returns": back}}
