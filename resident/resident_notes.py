"""Short notes Hotaru leaves the owner: something he wants, needs or wants to show.

A note stands on his moon until the owner puts it away. It asks for no answer and never counts as something waiting.
"""
from core import messaging
from core import studio_base

ROW = "notes"  # its row in the ``resident`` table
STANDING, KEPT, TEXT = 12, 200, 400


class Notes:
    def __init__(self, resident):
        self.r, self.studio = resident, resident.studio

    def all(self):
        """Every note, newest first."""
        return list((self.studio.store.tables.get("resident", {}).get(ROW) or {}).get("all", ()))

    def _change(self, work):
        with self.studio.store.transaction():
            notes = [dict(n) for n in self.all()]
            out = work(notes)
            self.studio.store.commit({"resident": {ROW: {"all": notes[:KEPT]}}})
            return out

    @staticmethod
    def _find(notes, key):
        at = next((i for i, n in enumerate(notes) if n["id"] == key), None)
        if at is None:
            raise studio_base.ToolError("No such note. read lists them")
        return at

    def tool(self, args):
        """He reads his notes, leaves one or takes one back."""
        action = args.get("action")
        allowed = {"read": set(), "leave": {"text", "path"}, "take_back": {"id"}}
        if action not in allowed or set(args) - {"action"} - allowed[action]:
            raise studio_base.ToolError("read; leave with text, and path if you like; take_back with id")
        if action == "leave":
            text, path = args.get("text"), args.get("path")
            if not isinstance(text, str) or not text.strip() or len(text) > TEXT:
                raise studio_base.ToolError("text is up to " + str(TEXT) + " characters")
            found = self.r.self.visible([path]) if path is not None else [None]
            if not found:
                raise studio_base.ToolError("path is one file you can open, from the vault's top folder")

            def leave(notes):
                if sum(not n["away"] for n in notes) >= STANDING:
                    raise studio_base.ToolError("You have " + str(STANDING) + " notes standing. Take one back first")
                notes.insert(0, {"id": messaging.new_id("not"), "at": self.r.clock(), "text": " ".join(text.split()), "path": found[0], "read": None, "away": False})
            self._change(leave)
        elif action == "take_back":
            self._change(lambda notes: notes.pop(self._find(notes, args.get("id"))))
        return {"notes": [{"id": n["id"], "text": n["text"], "path": n["path"], "robin": "put it away" if n["away"] else "read it" if n["read"] else "has not opened it yet"}
                          for n in self.all()[:20]]}

    # -- what the owner does -----------------------------------------------------------------------

    def read(self):
        """The owner opened the notes. He is told once, as a fact."""
        new = [n for n in self.all() if not n["read"]]
        if new:
            now = self.r.clock()
            self._change(lambda notes: [n.update(read=n["read"] or now) for n in notes])
            self.r.self.tell(["Robin read your note: " + n["text"] for n in reversed(new)])

    def put_away(self, key, away):
        def work(notes):
            notes[self._find(notes, key)]["away"] = away
        self._change(work)
