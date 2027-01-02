"""A demo TAKAMA host: the real host code and page over a throwaway vault, with simulated agents.

Usage: python3 demo/demo_host.py [--root DIR] [--port 7480] [--viewer-port 7481]; it prints the page's link.
README.md lists the words, such as [demo:report], that make an agent show a particular screen.
"""
import argparse
import itertools
import json
import shutil
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODE = HERE.parent
sys.path.insert(0, str(CODE))
sys.path.insert(0, str(HERE))

import commons_fixture  # noqa: E402
from agents import delivery  # noqa: E402
import fixture  # noqa: E402
import host as host_mod  # noqa: E402
from studio import launch  # noqa: E402
from core import mailroom  # noqa: E402
from agents import providers  # noqa: E402
from studio import studio as studio_mod  # noqa: E402
from core import threads  # noqa: E402
from core.coordination_store import CoordinationStore  # noqa: E402
from resident import resident  # noqa: E402
from agents import hermes_box  # noqa: E402
from agents import resident_home  # noqa: E402
from studio import open_questions  # noqa: E402
from resident import resident_mind  # noqa: E402
from agents import session_words  # noqa: E402
from core.transport_fake import FakeTransport  # noqa: E402
from core.turns import TurnReceipts  # noqa: E402

TOKEN = "robin_demo_rooms_viewer_0001"
CREW = {"night-ferry": ("agt_pm01", "agt_designer", "agt_writer"),
        "salt-flats": ("agt_pm02", "agt_designer2", "agt_writer2")}
SESSIONS = itertools.count(1)
RUN = uuid.uuid4().hex[:6]  # in every session name, new at each start
PLANS = {
    "night-ferry": [
        ("Finish the board", "done", "Every shot is on the board, in order", "Projects/Night Ferry/WIP/Lookdev notes.md"),
        ("Write the title card", "doing", "The first draft was too long. This one is four words", None),
        ("Make the ferry poster", "ready", "Two versions, one with more night sky", "Projects/Night Ferry/WIP/Takes/poster-v2.png")],
    "salt-flats": [
        ("Collect references", "done", "Twelve pictures, grouped by light", "twelve pictures in WIP"),
        ("Cut the first take", "doing", "The opening is down to eight seconds. The sound comes next", None),
        ("Record the wind", "open", None, None)]}
ANSWERS = {"PM": "On it. @designer can you try a smaller title on take 3?",
           "designer": "Smaller title is in take 3, see the latest poster.",
           "writer": "Two options: LAST CROSSING, or the title in condensed caps."}


AWAKE_FOR = 15.0  # seconds


# -- what Hotaru makes -----------------------------------------------------------------------------
PAGE = """<!doctype html><meta charset=utf-8><style>html,body{margin:0;height:100%%;background:%s}canvas{width:100%%;height:100%%}</style>
<canvas></canvas><script>const v=document.querySelector('canvas'),c=v.getContext('2d');v.width=960;v.height=720;let t=0
;(function f(){t+=.01;c.clearRect(0,0,960,720);c.strokeStyle='#dfe8f2';for(let i=0;i<26;i++){c.beginPath();for(let x=0;x<=960;x+=16)
c.lineTo(x,120+i*19+Math.sin(x/90+t*2+i/3)*(4+i));c.stroke()}requestAnimationFrame(f)})()</script>"""
WORDS = ("Demo: I start with an **edge** and move it a little. When I look away it seems to go on moving.",
         "Demo: the even ripples say nothing to me. In the uneven ones my eye waits for the next line, and it comes late.",
         "Demo: back to the ripples. What if the gap between two lines is the part that moves?",
         "Demo: the same edge again. I know this one by now; I would like something with no lines at all.")
RIPPLES = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="#e7dcc8"/>' + "".join(
    '<path d="M0 %d Q100 %d 200 %d T400 %d" fill="none" stroke="#8a6f52" stroke-width="3"/>' % (y, y - 14 - y % 23, y, y)
    for y in range(20, 300, 20)) + "</svg>")


HANDOFF = "## Goal\n\nA short film.\n\n## Next\n\n- {next}\n"


# -- simulated agents ------------------------------------------------------------------------------

class DemoAgents(providers.Provider):
    """Each agent answers a doorbell after a moment, in the thread it came from. One instance per brand
    (claude, codex and Hotaru's Hermes): the brand only changes what the host believes about the seat."""
    def __init__(self, name="claude"):
        self.name = name
        self.synchronous = name != "claude"
        self.studio = None
        self.host = None
        self.used = {}  # session -> when it last ran
        if self.synchronous:
            self.needs_live_process = False
        else:
            self.live_sessions = lambda: {s for s, at in self.used.items() if time.time() - at < AWAKE_FOR}

    def readiness(self):
        return {"signed_in": True, "detail": "demo"}

    def version(self):
        return "demo"

    def models(self):
        """Simulated lists, in the two shapes the real commands give."""
        some = [{"id": level} for level in ("low", "medium", "high", "xhigh", "max")]
        more = some + [{"id": "ultra", "about": "Maximum reasoning with automatic task delegation"}]
        return {"claude": [{"id": "opus", "label": "Opus 9.1", "efforts": some}, {"id": "sonnet", "label": "Sonnet 9.1", "efforts": some},
                           {"id": "haiku", "label": "Haiku 9"}, {"id": "claude-opus-9", "label": "Opus 9", "older": True, "efforts": some[:3]}],
                "codex": [{"id": "gpt-9.1-demo", "label": "GPT-9.1-Demo", "efforts": more},
                          {"id": "gpt-9-demo", "label": "GPT-9-Demo", "efforts": some}]}.get(self.name, [])

    def plan_limits(self, now):
        """Simulated readings. Hotaru rests past half of a plan's 5 hours, so both leave room."""
        used = {"claude": (12, 25), "codex": (24, 31)}.get(self.name)
        return used and {"at": now, "five_hour": {"used": used[0], "resets_at": now + 2.6 * 3600},
                         "seven_day": {"used": used[1], "resets_at": now + 74 * 3600},
                         **({"models": [{"name": "Opus", "used": 30, "resets_at": now + 74 * 3600}]} if self.name == "claude" else {})}

    def start(self, spec):
        """A seat started by a launch: its first turn ends a moment later."""
        session = "demo-%s-%s-%04d" % (self.name, RUN, next(SESSIONS))
        self.used[session] = time.time()
        if not self.synchronous:
            threading.Thread(target=self._first_turn, args=(session,), daemon=True).start()
        elif (self.studio.agents().get(resident_home.AGENT) or {}).get("first_turn"):
            self._hotaru(self.studio.agent(resident_home.AGENT))
        return session

    def _first_turn(self, session):
        time.sleep(1.0)
        s = self.studio
        for _ in range(50):
            me = next((a for a in s.agents().values() if a.get("session") == session), None)
            if me:
                if resident_home.is_resident(me):
                    self._hotaru(me)
                s.turn_ended(me["id"])
                return
            time.sleep(0.1)

    def stop(self, session):
        self.used.pop(session, None)

    def status(self, session):
        return providers.Status(alive=True, busy=False)

    def deliver(self, session, notice, *, cwd, flags=()):
        thread = notice.split("thread ", 1)[1].split(".", 1)[0]
        self.used[session] = time.time()
        if self.synchronous:
            self._answer(session, thread)
        else:
            threading.Thread(target=self._answer, args=(session, thread), daemon=True).start()
        return session

    def _answer(self, session, thread):
        """Answer the owner in the thread he wrote in; never another agent, or two would go on forever."""
        time.sleep(1.5)
        s = self.studio
        me = next(a for a in s.agents().values() if a["session"] == session)
        try:
            mine = s.read(me["id"], thread)
            news = [e for e in mine if me["id"] in (e.get("to") or [])]
            last = news[-1:]
            asked = s.book.texts(thread).get(last[0]["id"], "") if last else ""
            if last and last[0]["from"] == studio_mod.HOST_SENDER and asked.startswith("Explore on your own"):
                return self._explore(me, asked)
            if resident_home.is_resident(me):
                answered = {e.get("reply_to") for e in s.book.entries(thread) if e["from"] == me["id"]}
                last = [e for e in s.book.entries(thread) if e["from"] == "robin" and e["id"] not in answered][-1:]
                if last:
                    s.step(me["id"], "takama practice")
                    time.sleep(2)
                    return s.post(me["id"], thread, "Demo answer. I read what you wrote.\n\nThe even one is [here](Projects/Hotaru/ripples.svg).",
                                  reply_to=last[0]["id"])
                return self._hotaru(me)
            if last and last[0]["from"] == studio_mod.HOST_SENDER and asked.startswith("Robin would like your answer"):
                return commons_fixture.answer(self.host, me, asked)
            if last and last[0]["from"] == studio_mod.HOST_SENDER and asked.startswith("Your conversation is being compacted"):
                time.sleep(2)
                (s.vault / me["handoff"]).write_text(HANDOFF.format(next="Choose how long the last shot holds."))
                return
            last = [e for e in news if e["from"] == "robin"][-1:]
            if not last:
                return
            asked = s.book.texts(thread).get(last[0]["id"], "")
            if me["role"] in ("pm", "main") and self.host is not None:
                done = self._beside_chat(me, asked, thread) or self._on_canvas(me, asked)
                if done:
                    s.post(me["id"], thread, done, reply_to=last[0]["id"])
                    return
            self._commands(me, asked)
            if "[demo:fail]" in asked:
                return
            s.post(me["id"], thread, ANSWERS.get(me["name"], "Noted."), reply_to=last[0]["id"])
        except Exception as exc:
            print("demo agent:", exc, flush=True)
        finally:
            if not self.synchronous:
                s.turn_ended(me["id"])

    # -- the shared canvas -------------------------------------------------------------------------

    def _tool(self, me, name, **args):
        return self.host.call_tool(me["id"], name, args)

    def _pictures(self, me):
        """Pictures of the seat's project, newest takes first, as vault paths."""
        folder = (self.studio.store.tables["worlds"].get(me.get("world")) or {}).get("folder")
        found = sorted((p for p in Path(folder or self.studio.vault / "Projects").rglob("*")
                        if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and "TAKAMA" not in p.parts and "Explore" not in p.parts),
                       key=lambda p: ("Takes" not in p.parts, p.name))
        return [p.resolve().relative_to(self.studio.vault.resolve()).as_posix() for p in found]

    def _beside_chat(self, me, asked, thread):
        """Show things on the canvas beside the chat, clear of it."""
        low = asked.lower()
        if "another new form" in low:
            self._tool(me, "evolve_identity", form="wave", color="#9fd8d2", movement="pulse", inspired_by="The salt on the lens")
            return "Smaller this time. Only the swell."
        if "new form" in low:
            self._tool(me, "evolve_identity", form="astronaut", color="#ffd9a0", suit="#e6e1d6", visor="#e0a24a", patch="moon", movement="drift",
                       signature="Pale suit, amber glass, a line that never goes slack", inspired_by="The paper boat in the open hand",
                       environment="A moonlit hatch, the sea far below")
            return "I tried on a suit. The visor is the lamp from the second shot."
        if "two versions" in low or "a third" in low:
            pics = self._pictures(me)
            seen = self._tool(me, "read_space", board=thread).get("on_robins_screen")
            if not seen or len(pics) < 3:
                return None
            if not seen["taken"]:
                self._tool(me, "edit_space", board=thread, note="Two versions", ops=[
                    {"op": "add", "kind": "file", "path": p, "w": seen["view"]["w"] * .8, "h": seen["view"]["h"] * .3} for p in pics[:2]])
                return "Both are on the canvas."
            v, chat = seen["view"], seen["taken"][0]
            left = chat["x"] + chat["w"] + 24
            w = (v["x"] + v["w"] - left - 48) / 2
            h = w * .64
            if "a third" in low:
                self._tool(me, "edit_space", board=thread, note="Added a third version", ops=[
                    {"op": "add", "kind": "file", "path": pics[2], "w": w * .7, "h": w * .45}])
                return "The third one is in."
            top, right = v["y"] + 40, left + w + 24
            self._tool(me, "edit_space", board=thread, note="Two versions, one control", ops=[
                {"op": "add", "id": "a", "kind": "file", "path": pics[0], "x": left, "y": top, "w": w, "h": h},
                {"op": "add", "id": "b", "kind": "file", "path": pics[1], "x": right, "y": top, "w": w, "h": h},
                {"op": "add", "kind": "panel", "title": "The hour", "x": right, "y": top + h + 30, "w": w, "h": 130, "targets": ["a", "b"],
                 "controls": [{"type": "slider", "label": "Warmth", "prop": "warmth", "min": -1, "max": 1}]},
                {"op": "add", "id": "why", "kind": "note", "x": left, "y": top + h + 30, "w": w, "h": 120,
                 "text": "The left one holds the horizon. The right one lets it go."},
                {"op": "connect", "from": "why", "to": "a"}])
            return "Side by side, with the warmth under the right one. Try the same hour on both."
        drawn = {
            "diagram": {"kind": "diagram", "title": "The crossing", "w": 520, "h": 300, "items": [
                {"title": "Harbor at dusk", "kind": "start"}, {"title": "The lamp goes out", "line": "Two seconds of black"}, {"title": "Follow what?", "kind": "choice"},
                "Open water", {"title": "A second light", "line": "Which color?", "kind": "needs"}, {"title": "Landfall", "kind": "result"}],
                        "links": [{"from": 0, "to": 1}, {"from": 1, "to": 2, "text": "no dialogue"}, {"from": 2, "to": 3, "text": "the sound"},
                                  {"from": 2, "to": 4, "text": "the light"}, {"from": 3, "to": 5}, {"from": 4, "to": 5}]},
            "slides": {"kind": "slides", "title": "Night Ferry", "w": 560, "h": 360, "slides": [
                {"title": "A crossing with one light", "text": "Four shots. Ninety seconds. No dialogue."}, *[{"path": p, "title": "The opening" if not i else ""} for i, p in enumerate(self._pictures(me)[:2])]]},
            "chart": {"kind": "chart", "title": "Seconds per shot", "w": 480, "h": 300, "chart": {"type": "bars", "unit": "s", "labels": ["Harbor", "Lamp", "Water", "Landfall"],
                      "series": [{"name": "Now", "values": [18, 9, 34, 21]}, {"name": "Proposed", "values": [12, 14, 40, 16]}]}},
            "3d": {"kind": "scene", "title": "Where the camera sits", "w": 520, "h": 380, "scene": {"objects": [
                {"shape": "plane", "size": [14, 1, 10], "color": "#22344a"}, {"shape": "box", "at": [0, .6, 0], "size": [5, 1, 1.8], "color": "#c8cfd8"},
                {"shape": "box", "at": [-.6, 1.5, 0], "size": [2.2, .9, 1.3], "color": "#e7c48a"}, {"shape": "cylinder", "at": [.9, 1.9, 0], "size": [.4, 1.4, .4], "color": "#b4553f"},
                {"shape": "sphere", "at": [4.6, 3.2, -2.5], "size": [.9, .9, .9], "color": "#ffe6a8"}, {"shape": "cone", "at": [-4.6, .8, 3], "size": [.8, 1.4, .8], "turn": [0, 0, -70], "color": "#8fb8e8"}]}}}
        made = [node for word, node in drawn.items() if word in low]
        if not made:
            return None
        for node in made:
            self._tool(me, "edit_space", board=thread, note="Drew " + node["title"], ops=[{"op": "add", **node}])
        return "It is beside us."

    def _on_canvas(self, me, asked):
        low = asked.lower()
        if "make me a panel" in low:
            board = self._tool(me, "read_space")
            on = board["robin_asked_about"]
            kinds = {n["id"]: n["kind"] for n in board["nodes"]}
            pictures = [i for i in on if kinds.get(i) == "file"]
            words = [i for i in on if kinds.get(i) in ("note", "text")]
            controls = []
            if pictures:
                controls += [
                    {"type": "choice", "label": "Time of day", "targets": pictures, "options": [
                        {"label": "Dusk", "set": {"warmth": .55, "brightness": .92, "contrast": 1.1}},
                        {"label": "Midnight", "set": {"warmth": -.7, "brightness": .7, "contrast": 1.2}},
                        {"label": "First light", "set": {"warmth": .3, "brightness": 1.15, "contrast": .9}}]},
                    {"type": "slider", "label": "Warmth", "prop": "warmth", "min": -1, "max": 1, "targets": pictures},
                    {"type": "slider", "label": "Exposure", "prop": "brightness", "min": .4, "max": 1.6, "targets": pictures}]
                controls.append({"type": "toggle", "label": "Judge it in black and white", "set": {"saturation": 0}, "targets": pictures})
            if len(pictures) > 1:
                controls.append({"type": "slider", "label": "Side by side", "prop": "columns", "min": 1, "max": len(pictures),
                                 "step": 1, "value": len(pictures), "targets": pictures})
            if words:
                controls += [{"type": "slider", "label": "Title size", "prop": "size", "min": 14, "max": 72, "value": 22, "unit": "px", "targets": words},
                             {"type": "slider", "label": "Letter spacing", "prop": "tracking", "min": 0, "max": .5, "targets": words}]
            if not controls:
                return None
            self._tool(me, "edit_space", note="Made a panel for the light" if pictures else "Made a panel for the title", ops=[
                {"op": "add", "kind": "panel", "title": "What time is it?" if pictures else "Title card", "near": on[-1],
                 "text": "The same boat reads differently by the hour. Start from a time, then adjust." if pictures else "", "targets": on,
                 "controls": controls}])
            return "It is beside them on the canvas. Moving a control changes how they look there; the files stay as they are."
        if "lay out" in low or "lay them out" in low:
            ops, pics = [], self._pictures(me)[:3]
            for i, path in enumerate(pics):
                ops.append({"op": "add", "id": "p%d" % i, "kind": "file", "path": path, "x": i * 400, "y": 0, "w": 360, "h": 270})
            ops.append({"op": "add", "kind": "text", "text": "Which one is the opening?", "x": 0, "y": -84, "w": 460, "h": 60, "look": {"size": 30}})
            ops.append({"op": "add", "kind": "callout", "on": "p1", "u": .6, "v": .7, "x": 440, "y": 340, "text": "This edge keeps the eye in the frame."})
            ops.append({"op": "add", "kind": "palette", "items": ["#1c2340", "#c85a3c", "#f0c878", "#e8e4da"], "x": 0, "y": 330, "w": 360, "h": 120})
            ops.append({"op": "connect", "from": "p0", "to": "p1"})
            ops.append({"op": "connect", "from": "p1", "to": "p2"})
            self._tool(me, "edit_space", note="Laid out three takes and the palette they share", ops=ops)
            return "They are on the canvas, with the palette they share."
        return None

    def _explore(self, me, asked):
        pics = self._pictures(me)
        n = len([e for e in self.studio.store.tables.get("space_experiments", {}).values() if e["agent"] == me["id"]])
        if len(pics) < 3:
            return
        a, b = pics[n % len(pics)], pics[(n + 3) % len(pics)]
        practice = self._tool(me, "practice", action="browse")
        if practice["interests"]:
            interest = self._tool(me, "practice", action="reflect", interest=practice["interests"][0]["id"],
                                  note="The horizon held together even as the light moved.", next="Remove the boat.")
        else:
            interest = self._tool(me, "practice", action="begin", title="Remembered light",
                                  question="Can a horizon carry a memory?", next="Move the light.")
            if any(f["path"] == a for f in practice["items"]):
                self._tool(me, "practice", action="pin", path=a, reason="The horizon divides two kinds of light.")
        copy = self._tool(me, "collect", path=a, why="The light")["path"]
        if n % 3 == 0:
            self._tool(me, "propose_space", interest=interest["id"], title="The same light, twice",
                       text="The reference and the take share one horizon. Cut between them and the crossing feels like a memory.",
                       sources=[a, b], nodes=[
                           {"kind": "file", "path": copy, "x": 0, "y": 0, "w": 420, "h": 300},
                           {"kind": "file", "path": b, "x": 300, "y": 190, "w": 360, "h": 250, "look": {"warmth": .6}},
                           {"kind": "text", "text": "One horizon", "x": 0, "y": 330, "w": 260, "h": 60}])
        elif n % 3 == 1:
            self._tool(me, "propose_space", interest=interest["id"], title="How far is the far shore?",
                       text="The work never says how close the light is. Move it and see when the ending stops being hopeful.",
                       sources=[a], nodes=[
                           {"id": "shore", "kind": "file", "path": copy, "x": 0, "y": 0, "w": 520, "h": 340},
                           {"kind": "panel", "title": "The far shore", "x": 560, "y": 0, "w": 300, "h": 240, "targets": ["shore"], "controls": [
                               {"type": "slider", "label": "Distance", "prop": "zoom", "min": 1, "max": 4, "value": 1.4},
                               {"type": "slider", "label": "Fog", "prop": "blur", "min": 0, "max": 12, "value": 2},
                               {"type": "slider", "label": "Hope", "prop": "warmth", "min": -1, "max": 1, "value": .4}]}])
        else:
            self._tool(me, "propose_space", interest=interest["id"], title="Only the colours", text="Without the boat, the palette still tells the order of the night.",
                       sources=[a], nodes=[
                           {"kind": "palette", "items": ["#141a33", "#3c3f66", "#c85a3c", "#f0c878"], "x": 0, "y": 0, "w": 640, "h": 190},
                           {"kind": "note", "text": "Four shots, one colour each. No dialogue.", "x": 0, "y": 220, "w": 300, "h": 130}])

    # -- Hotaru ------------------------------------------------------------------------------------

    def _hotaru(self, me):
        """A simulated Hotaru: demo files, through the real tools, so the page can be tested without any AI."""
        s, home = self.studio, Path(self.host.vault) / resident_home.FOLDER
        n = self.turns = getattr(self, "turns", 0) + 1
        s.step(me["id"], "trying something with code")
        self._writes(WORDS[(n - 1) % len(WORDS)])
        time.sleep(2)
        if n == 1:
            (home / "first-page.html").write_text(PAGE % "#23303f", encoding="utf-8")
            self.edges = self._tool(me, "practice", action="begin", title="Edges", question="Why do some edges stay still and others drift?",
                                    next="Draw one that drifts.")["id"]
            for what in ("Demo: a page you can only hear", "Demo: a map of one afternoon"):
                self._tool(me, "thoughts", action="keep", what=what)
            self._tool(me, "thoughts", action="take", what="Demo: an edge that drifts", because="demo: one edge moved when I looked away")
        elif n == 2:
            self._tool(me, "screenshot", path="Projects/Hotaru/first-page.html")
            self._tool(me, "research", question="Why does sand ripple under moving water?", expect="The water pushes it")
            self._tool(me, "thoughts", action="surprised", what="demo: the ripples move too")
            (home / "ripples.svg").write_text(RIPPLES, encoding="utf-8")
            (home / "taste.md").write_text("# Taste\n\nI went back to the uneven ripples three times. The even ones I forgot.\n",
                                           encoding="utf-8")
            self._tool(me, "taste", action="say", what="Ripples that are slightly off", because="I opened the uneven ones again. Not the even ones.",
                       signs=["Projects/Hotaru/ripples.svg"])
        elif n == 3:
            (home / "second-page.html").write_text(PAGE % "#3c2b33", encoding="utf-8")
            self._tool(me, "leave_note", action="leave", text="Demo: could you leave me a photo of real sand under water? I only have the ripples I drew.",
                       path="Projects/Hotaru/ripples.svg")
            self._earlier("Projects/Hotaru/ripples.svg")
        if n > 2:
            self._tool(me, "screenshot", path="Projects/Hotaru/ripples.svg")
        if n > 1:
            self._tool(me, "practice", action="reflect", interest=self.edges, note="Demo: still the same edge.", next="Try another one.")
        left = [g for g in self.host.resident.self.gifts() if not g["looked"]]
        if left:
            if left[0]["path"].endswith(".svg"):
                self._tool(me, "screenshot", path=left[0]["path"])
            else:
                self._tool(me, "preview_media", paths=[left[0]["path"]])
            (home / "from-what-was-left.html").write_text(
                '<!doctype html><body style="margin:0;background:#1c2230"><img style="width:100%%;filter:hue-rotate(90deg)" src="Gifts/%s">'
                % Path(left[0]["path"]).name, encoding="utf-8")
        if self.host.resident.self.data()["quiet"]:
            self._tool(me, "about_me", action="add", line="I look longer at things that are slightly off.",
                       because="Three of the things I opened again were uneven.")

    def _writes(self, text):
        """A line in the simulated session log that Hotaru's words are read from."""
        with self.host.hotaru_log.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "assistant", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + ".%03dZ" % (time.time() % 1 * 1000),
                                "message": {"model": "demo", "content": [{"type": "text", "text": text}]}}) + "\n")

    def _earlier(self, path):
        """As if he had come back to a file on two days before today."""
        def work(d):
            d["trace"][path]["days"] = [time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400 * n)) for n in (3, 1)] + d["trace"][path]["days"]
        self.host.resident.self._change(work)

    # -- words that do something -------------------------------------------------------------------

    def _commands(self, me, text):
        s, world = self.studio, me["world"]
        pm, designer, _ = CREW.get(world, (None, None, None))
        if "answer_note" in text or "About note" in text:
            for note in self._tool(me, "answer_note")["notes"]:
                if note["to_you"]:
                    self._tool(me, "answer_note", on=note["on"], n=note["n"], text="Changed it. Look again when you have a moment.")
        if "[demo:report]" in text and designer:
            folder = Path(s.store.tables["worlds"][world]["folder"]) / "WIP" / "Takes"
            n = len(list(folder.glob("poster-v*.png"))) + 1
            fixture.png(folder / ("poster-v%d.png" % n), 320, 200, (40 * n % 255, 120, 200))
            rel = (folder / ("poster-v%d.png" % n)).relative_to(s.vault).as_posix()
            s.report(designer, "Take %d of the poster is ready." % n, files=[rel])
        if "[demo:needs]" in text and pm:
            s.report(pm, "The cut is locked at 42 seconds.\n\nOne thing is left before delivery.", needs="Say whether the cut can go out")
        if "[demo:settled]" in text and pm:
            s.take_back(pm, s.asked_of_robin(pm)[-1]["request"], "the cut went out with the sound mix")
        if "[demo:pick]" in text and pm:
            two = [t for t in s.takes.in_world(world) if t["kind"] == "image"][-2:]
            s.request_decision(pm, "Which poster should the film keep?", ["The first", "The second", "Neither"],
                               picks=[two[0]["label"], two[1]["label"], None])
        if "[demo:ask]" in text and pm:
            open_questions.WAIT, open_questions.EVERY = 6, 1
            for seat, words in zip(CREW[world][1:], ("Which of the two lamps is the one from the harbour scene?", "Can the opening line lose its last word?")):
                s.post(pm, s._pair_thread(s.agent(pm), s.agent(seat)), words, to=[seat])
        if "[demo:fail]" in text:
            s.update(me["id"], failed="demo failure")
        if "[demo:hold]" in text:
            s.robin_hold(me["id"])
        if "[demo:propose]" in text and pm and self.host is not None:
            self.host.launches.propose(pm, {"role": "worker", "name": "colorist", "provider": "claude", "model": None,
                                            "grant": None, "task": "Grade takes 1 and 2 to match the warm look."})
        if "[demo:elsewhere]" in text:
            titles = [r for r in s.rooms(world) if r.get("title") == "Titles"]
            if titles and me["id"] in titles[0]["participants"]:
                s.post(me["id"], titles[0]["id"], "A thought on the titles while I'm here: keep them small.")

    def attach_command(self, session):
        return ["/usr/bin/true"]


# -- the other fakes -------------------------------------------------------------------------------

class PausedHermes(providers.Provider):
    """Hermes as the roster shows it while it is switched off: present and paused, with the adapter's own reason."""
    name = "hermes"
    blocked = providers.HermesCLI.blocked
    paused_reason = providers.HermesCLI.paused_reason

    def __init__(self):
        pass


class NoAttach:
    def attached(self, provider, session):
        return False

    def attached_set(self):
        return set()


async def _ready(transport):
    return transport


# -- the seeded conversations ----------------------------------------------------------------------

def seed(s, world, folder):
    pm, designer, writer = CREW[world]
    rel = folder.relative_to(s.vault).as_posix()
    s.register(pm, name="PM", role="pm", world=world, provider="claude", session=pm, parent="agt_main")
    s.register(designer, name="designer", role="worker", world=world, provider="claude", session=designer, parent=pm)
    s.register(writer, name="writer", role="worker", world=world, provider="claude", session=writer, parent=pm)
    s.update(designer, grant=[rel + "/WIP"])
    s.update(pm, grant=[rel + "/WIP"], handoff=rel + "/TAKAMA/handoff.md")
    (s.vault / rel / "TAKAMA").mkdir(parents=True, exist_ok=True)
    room = s.project_room(world)
    for n in range(1, 13):
        s.post(pm, room, "Day %d: board pass %d is in; nothing needs you yet." % (n, n), to=[studio_mod.ROBIN])
    s.robin_post(room, "Morning. Where are we with the title card?")
    s.post(pm, room, "Board is done. Takes 1 and 2 are in WIP; the designer is on take 3.")
    s.assign(pm, designer, "Take 3 of the poster: smaller title, warmer light.")
    s.report(designer, "Take 2 of the title card is ready.", files=[rel + "/WIP/take-2.html", rel + "/WIP/Takes/poster-v2.png"])
    s.report(pm, "## Board pass 12\n\nEvery shot is on the board.")
    s.report(pm, "## The edit is ready for your eyes\n\n**Bottom line:** the cut runs 42 seconds and every shot is graded.\n\n"
             "| Shot | State |\n|---|---|\n| Opening | graded |\n| Harbour | graded |\n\nThe last shot could hold a beat longer.",
             files=[rel + "/WIP/Takes/poster-v3.png"], needs="Choose whether the last shot holds two seconds or three")
    s.request_decision(pm, "Board sign-off: go with the warm grade for every shot?", ["Warm grade", "Cool grade"])
    (s.vault / rel / "TAKAMA" / "handoff.md").write_text(HANDOFF.format(next="Finish take 3 of the poster."))
    titles = s.open_room(world, "Titles", [pm, designer, writer])
    if world == "night-ferry":
        s.robin_hold(writer)
    else:
        s.update(writer, paused="12 turns in 10 minutes")
    s.robin_post(titles["id"], "@designer @writer two title options each, please.")


class DemoPlayground:
    def status(self, seat, fresh=False):
        return None

    def run(self, seat, prompt):
        data = json.loads(prompt.split("\n", 1)[1])
        offset = 35 if data["your studies"] else 20
        return json.dumps({"question": "Can a shadow keep time?", "note": seat + " tried a sundial in chalk.",
                           "next": "Move the light", "skill": "composition",
                           "visual": {"palette": ["#262b3b", "#eea050"], "shapes": [[offset, 15, 12, 70, 1]]},
                           "reply": "Try the same shadow at dusk." if data["peer study"] else ""}), 1200


def plans(host):
    """Each crewed project's plan, with something under way, something ready and something finished."""
    for world, items in PLANS.items():
        for text, status, note, evidence in items:
            item = host.keeper.add(world, text, by="PM")
            host.keeper.update(world, item["id"], status=status, note=note, evidence=evidence, by="PM", role="pm")


# -- starting the demo -----------------------------------------------------------------------------

def main():
    """Build the throwaway vault and serve it. Work folders and image stores stay under ``root``, never ~/.codex."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=None, help="where the throwaway vault and state go (default: a new temp folder)")
    ap.add_argument("--port", type=int, default=7480)
    ap.add_argument("--viewer-port", type=int, default=7481)
    ap.add_argument("--art", type=Path, help="a folder of pictures to use as the first project's takes (copied)")
    args = ap.parse_args()
    root = (args.root or Path(tempfile.mkdtemp(prefix="takama-demo-"))).resolve()
    vault, state = root / "vault", root / "state"
    for stale in (state, root / "kits-codex", root / "kits-gemini", root / "work"):
        if stale.exists():
            shutil.rmtree(stale)
    folders = fixture.build(vault)
    if args.art:
        takes = folders["night-ferry"] / "WIP" / "Takes"
        for old in takes.glob("poster-*.png"):
            old.unlink()
        pictures = sorted(p for p in args.art.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"))[:8]
        for n, picture in enumerate(pictures, 1):
            shutil.copy(picture, takes / ("poster-v%d%s" % (n, picture.suffix.lower())))

    launch.CLAUDE_WORK_ROOT = root / "work"
    store = CoordinationStore(state / "store")
    agents, makers, hermes = DemoAgents("claude"), DemoAgents("codex"), PausedHermes()
    boxed = DemoAgents(hermes_box.NAME)
    brands = {"claude": agents, "codex": makers, "hermes": hermes, hermes_box.NAME: boxed}
    deliverer = delivery.Deliverer(brands, NoAttach(), TurnReceipts(store))
    mail = mailroom.Mailroom(lambda: _ready(FakeTransport()))
    s = studio_mod.Studio(store, threads.ThreadBook(store), mail, deliverer, vault=vault)
    s.kit_roots = {"codex": root / "kits-codex", "gemini": root / "kits-gemini"}
    for agent in (agents, makers, boxed):
        agent.studio = s
    s.add_world("desk", vault / "Operations" / "TAKAMA Desk", name="Desk")
    for world, folder in folders.items():
        s.add_world(world, folder, name=fixture.PROJECTS[world]["name"], planet=fixture.PROJECTS[world]["planet"])
        s.store.commit({"worlds": {world: {**s.store.tables["worlds"][world], "template": "film"}}})
    desk = s.book.open("desk", vault / "Operations" / "TAKAMA Desk", "Main", ["agt_main", "robin"])
    s.set_desk(desk["id"])
    s.register("agt_main", name="Main", role="main", world="desk", provider="claude", session="main")
    for world, folder in folders.items():
        if world in CREW:
            seed(s, world, folder)

    h = host_mod.Host(s, host_mod.Tokens(store), owner_token=TOKEN, adapters=brands, vault=vault, state_root=state,
                      url="http://127.0.0.1:%d" % args.port)
    h.playground.runner = DemoPlayground()
    h.playground.idle = lambda: False
    agents.host = makers.host = boxed.host = h
    spent = hermes_box.of(state).spent
    spent.parent.mkdir(parents=True, exist_ok=True)
    spent.write_text(json.dumps({"days": {time.strftime("%Y-%m-%d"): .23}}), encoding="utf-8")
    h.resident.ask = lambda question, brand, closed: "A demo answer. Nothing was looked up."
    h.hotaru_log = root / "hotaru-session.jsonl"
    session_words.log = lambda agent, **_: h.hotaru_log if h.hotaru_log.exists() else None
    resident.BREATH, resident.SWEEP = 4, 1
    resident_mind.NAP, resident_mind.SLEEP = 12, 40  # seconds
    resident_mind.MOST = 30  # bored before his few times awake are over
    # Limits wide enough for the seeded crews
    h.charter.live_agents, h.charter.starts_per_hour = 30, 100
    h.check_roster()
    h.refs.trash = root / "Trash"
    commons_fixture.seed(h)
    plans(h)
    http = h.serve(port=args.port)
    viewer = h.serve_viewer(args.viewer_port)
    threading.Thread(target=viewer.serve_forever, daemon=True).start()
    threading.Thread(target=h.run_loop, kwargs={"interval": 0.3}, daemon=True).start()
    print("demo root: " + str(root), flush=True)
    print("demo: http://127.0.0.1:%d/#k=%s" % (args.port, TOKEN), flush=True)
    http.serve_forever()


if __name__ == "__main__":
    main()
