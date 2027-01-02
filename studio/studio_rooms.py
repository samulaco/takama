"""``Studio``'s rooms: who is in one, who a message there reaches, and pausing a room or an agent."""
from __future__ import annotations

import posixpath
import re

from studio import group
from core.studio_base import (
    Conflict, EVERYONE, HELD_BY_PM, HELD_BY_ROBIN, HOST_SENDER, MAX_ATTACHMENTS, ROOM_KINDS, ROBIN, THROUGH_PM, ToolError)


class Rooms:
    """Part of ``Studio``."""

    # -- rooms -------------------------------------------------------------------------------------

    def room(self, thread_id):
        """The thread's record when it is a room, else None."""
        record = self.book.thread(thread_id) if thread_id else None
        return record if record and record.get("room") else None

    def rooms(self, world=None):
        return [t for t in self.store.tables.get("threads", {}).values()
                if t.get("room") and (world is None or t["world"] == world)]

    def project_room(self, world):
        return self.store.tables.get("project_rooms", {}).get(world) if world else None

    def _world_folder(self, world):
        record = self.store.tables.get("worlds", {}).get(world)
        if record is None or world == "desk":
            raise ToolError("rooms live in a project world")
        return record

    @staticmethod
    def _room_title(title):
        title = " ".join(str(title or "").split())
        if not 1 <= len(title) <= 80:
            raise ToolError("a room title is 1-80 characters")
        return title

    def _room_members(self, members, world):
        """``members`` sorted, each once. Refused unless they are at most 12 agents of this project, or Main."""
        if not isinstance(members, list) or len(members) > 12:
            raise ToolError("a room has 0-12 agent members")
        for member in members:
            agent = self.agent(member)
            if agent["world"] != world and agent["role"] != "main":
                raise ToolError(agent["name"] + " is not in this project")
        return sorted(set(members))

    def open_room(self, world, title, members, *, lead=None, kind="work", opened_by=ROBIN):
        """A room in a project: the owner plus these agents. Returns the thread record."""
        if kind not in ROOM_KINDS:
            raise ToolError("a room is a project, work or direct room")
        title = self._room_title(title)
        world_record = self._world_folder(world)
        ids = self._room_members(members, world)
        if lead is None:
            pms = [m for m in ids if self.agent(m)["role"] == "pm"]
            lead = (pms or ids or [None])[0]
        if lead is not None and lead not in ids:
            raise ToolError("the lead must be a member of the room")
        record = self.book.open(world, world_record["folder"], title, ids + [ROBIN], opened_by=opened_by,
                                meta={"room": kind, "lead": lead, "paused": False})
        self.note(self._names([opened_by]) + " opened the room " + title, agent=None if opened_by == ROBIN else opened_by,
                  world=world)
        return record

    def open_room_tool(self, caller, title, members):
        """A PM opens a work room for its own workers."""
        me = self.agent(caller)
        if me["role"] != "pm":
            raise ToolError("a PM opens rooms for its own crew")
        if not isinstance(members, list) or not members:
            raise ToolError("name the crew members for the room")
        for member in members:
            agent = self.agent(member)
            if agent.get("parent") != caller:
                raise ToolError(agent["name"] + " is not in your crew")
        record = self.open_room(me["world"], title, [caller] + members, lead=caller, opened_by=caller)
        return {"thread": record["id"], "title": record["title"], "members": record["participants"]}

    def direct_room(self, agent_id):
        """The owner's room with one agent. Main's is the desk."""
        agent = self.agent(agent_id)
        if agent["role"] == "main":
            return self.desk_thread()
        existing = self.store.tables.get("direct_rooms", {}).get(agent_id)
        if existing:
            return existing
        record = self.open_room(agent["world"], "Robin and " + agent["name"], [agent_id], lead=agent_id, kind="direct")
        self.store.commit({"direct_rooms": {agent_id: record["id"]}})
        return record["id"]

    # -- Main and project leads --------------------------------------------------------------------

    def main_id(self):
        return next((a["id"] for a in self.agents().values() if a["role"] == "main"), None)

    def project_pm(self, world):
        """The project's PM, resting, stopped or failed included, or None when it has none that is not retired."""
        if world in (None, "desk"):
            return None
        agents = self.agents()
        room = self.book.thread(self.project_room(world) or "") or {}
        lead = agents.get(room.get("lead"))
        if lead and lead["role"] == "pm" and lead["world"] == world and not lead.get("retired"):
            return lead
        return next((a for a in agents.values() if a["role"] == "pm" and a.get("world") == world
                     and not a.get("retired")), None)

    def _through_pm(self, target, reply_to):
        """Main writes to a project's PM, never past it to a worker, unless it answers that worker's own message."""
        pm = self.project_pm(target.get("world")) if target["role"] == "worker" else None
        if pm is None:
            return
        parent = self.store.tables.get("thread_entries", {}).get(reply_to or "") or {}
        if parent.get("from") == target["id"]:
            return
        record = self.store.tables.get("worlds", {}).get(target.get("world")) or {}
        raise ToolError(THROUGH_PM.format(project=record.get("name") or target.get("world"), pm=pm["name"]))

    def _main_in_room(self, room_id, world):
        """Main sits in a project's room only while the project has no PM."""
        main = self.main_id()
        if not main or not room_id:
            return
        if self.project_pm(world) is None:
            self.book.join(room_id, main)
        else:
            self.book.leave(room_id, main)

    def _new_project_room(self, world, record, members, lead=None):
        """The project's room, with the owner and these agents. Returns its id."""
        room = self.book.open(world, record["folder"], (record.get("name") or world) + " · project room", members + [ROBIN],
                              meta={"room": "project", "lead": lead, "paused": False})
        self.store.commit({"project_rooms": {world: room["id"]}})
        return room["id"]

    def ensure_project_room(self, world):
        """The project's room id, made when there is none yet, or None for the desk and unknown projects."""
        if world in (None, "desk"):
            return None
        world_record = self.store.tables.get("worlds", {}).get(world)
        if not world_record or not world_record.get("folder"):
            return None
        room_id = self.project_room(world)
        if room_id is None:
            main = self.main_id()
            return self._new_project_room(world, world_record, [main] if main and self.project_pm(world) is None else [])
        self._main_in_room(room_id, world)
        return room_id

    def _seat(self, record):
        """Put a new seat in its rooms: a PM leads its project's, workers join it, Main sits in those without a PM."""
        world = record.get("world")
        if record["role"] == "main":
            for room_world, room_id in self.store.tables.get("project_rooms", {}).items():
                self._main_in_room(room_id, room_world)
            return
        if record["role"] not in ("pm", "worker") or world in (None, "desk"):
            return
        world_record = self.store.tables.get("worlds", {}).get(world)
        if not world_record or not world_record.get("folder"):
            return
        room_id = self.project_room(world)
        if room_id is None:
            if record["role"] == "pm":
                self._new_project_room(world, world_record, [record["id"]], lead=record["id"])
            return
        self.book.join(room_id, record["id"])
        lead = self.agents().get((self.book.thread(room_id) or {}).get("lead") or "")
        if record["role"] == "pm" and (lead is None or lead.get("stopped") or lead.get("failed")):
            self.book.update(room_id, lead=record["id"])
        if record["role"] == "pm":
            self._main_in_room(room_id, world)

    # -- names and recipients ----------------------------------------------------------------------

    def mentions(self, text, candidates):
        """Agent ids named as ``@name`` in ``text``, longest names first. Main always answers to @Main."""
        found, spans = [], []
        main = self.main_id()
        named = []
        for agent_id, name in candidates.items():
            if name:
                named.append((agent_id, name))
            if agent_id == main and name and name.casefold() != "main":
                named.append((agent_id, "Main"))
        for agent_id, name in sorted(named, key=lambda kv: -len(kv[1])):
            if agent_id in found:
                continue
            for match in re.finditer(r"(?<![\w@])@" + re.escape(name) + r"(?![\w-])", text, re.I):
                if any(start <= match.start() < end for start, end in spans):
                    continue
                spans.append((match.start(), match.end()))
                found.append(agent_id)
                break
        return found

    def rename(self, agent_id, name):
        """The owner renames a seat. Names are unique among working seats, because @name addresses them."""
        agent = self.agent(agent_id)
        name = " ".join(str(name or "").split())
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._'&()+-]{0,39}", name):
            raise ToolError("a name is 1-40 letters, digits, spaces or . _ ' & ( ) + -")
        if name.casefold() in ("robin", "everyone", "takama") or (name.casefold() == "main" and agent["role"] != "main"):
            raise ToolError(name + " is taken by TAKAMA")
        for other in self.agents().values():
            if other["id"] != agent_id and not other.get("retired") and other["name"].casefold() == name.casefold():
                raise Conflict("another seat is already called " + other["name"])
        old = agent["name"]
        record = self.update(agent_id, name=name)
        self.book.names[agent_id] = name
        self.note("Robin renamed " + old + " to " + name, agent=agent_id, world=agent.get("world"))
        return record

    def _room_recipients(self, room, sender, text, reply_to):
        """``(recipients, newcomers)`` of a plain post: whoever is named, else the author replied to, else the lead. The owner may
        name anyone in the project, or Main while it has no PM."""
        members = [p for p in room["participants"] if p != ROBIN]
        candidates = {m: self.book.names.get(m, m) for m in members}
        if sender == ROBIN:
            pm = self.project_pm(room.get("world")) if room.get("room") == "project" else None
            for agent in self.agents().values():
                if agent["id"] not in candidates and not agent.get("stopped") and \
                        (agent["world"] == room["world"] or (agent["role"] == "main" and pm is None)):
                    candidates[agent["id"]] = agent["name"]
        named = self.mentions(text, candidates)
        everyone = bool(EVERYONE.search(text))
        if everyone:
            named = members + [n for n in named if n not in members]
        newcomers = [n for n in named if n not in members]
        if named or everyone:
            return [n for n in named if n != sender], newcomers
        if reply_to:
            parent = self.store.tables.get("thread_entries", {}).get(reply_to) or {}
            author = parent.get("from")
            if author and author != sender and author != HOST_SENDER and author in room["participants"]:
                return [author], []
        lead = room.get("lead")
        if sender == ROBIN and room.get("room") == "project":
            pm = self.project_pm(room["world"])
            if not pm or pm["id"] != lead or lead not in members:
                raise ToolError("Request a project lead before sending.")
            if pm.get("failed"):
                raise ToolError("The project lead is unavailable. Request a lead before sending.")
        if lead and lead != sender and lead in room["participants"]:
            return [lead], []
        main = self.main_id()
        if not lead and room.get("room") == "project" and main and main != sender and main in room["participants"]:
            return [main], []
        return ([ROBIN] if sender != ROBIN else []), []

    # -- changing and pausing ----------------------------------------------------------------------

    def robin_room(self, thread_id, changes):
        """The owner changes a room: title, lead, members or pause."""
        room = self.room(thread_id)
        if room is None:
            raise ToolError("not a room")
        updates = {}
        if "title" in changes:
            updates["title"] = self._room_title(changes["title"])
        members = None
        if "members" in changes:
            members = self._room_members(changes["members"], room["world"])
            if room["room"] == "direct" and members != [room["lead"]]:
                raise ToolError("a direct room keeps its one agent")
        lead = changes.get("lead", room.get("lead"))
        final = members if members is not None else [p for p in room["participants"] if p != ROBIN]
        if lead is not None and lead not in final:
            raise ToolError("the lead must be a member of the room")
        if "lead" in changes:
            updates["lead"] = lead
        if members is not None:
            for member in final:
                self.book.join(thread_id, member)
            for member in room["participants"]:
                if member != ROBIN and member not in final:
                    self.book.leave(thread_id, member)
        if "paused" in changes:
            if not isinstance(changes["paused"], bool):
                raise ToolError("paused must be true or false")
            updates["paused"] = changes["paused"]
        record = self.book.update(thread_id, **updates) if updates else self.book.thread(thread_id)
        if updates.get("paused") is False and room.get("paused"):
            self._resume_room(thread_id)
        what = ", ".join(sorted(set(updates) | ({"members"} if members is not None else set()))) or "nothing"
        self.note("Robin changed the room " + record["title"] + " (" + what + ")", world=record["world"])
        return record

    def _resume_room(self, thread_id):
        """Release the doorbells a paused room held, for those still in it."""
        held = {k: v for k, v in self.store.tables.get("room_held", {}).items() if v.get("thread") == thread_id}
        if held:
            members = set((self.book.thread(thread_id) or {}).get("participants") or [])
            still = {k: v for k, v in held.items() if v.get("to") in members}
            self.store.commit({"outbox": still, "room_held": {k: None for k in held}})
            self.flush_outbox()

    def robin_hold(self, agent_id):
        """The owner holds one agent: nothing wakes it until he releases it."""
        result = self.hold(agent_id)
        self.note(result["name"] + ": on hold (Robin)", agent=agent_id, world=result.get("world"))
        return result

    def hold(self, agent_id, *, by="robin"):
        """Hold one agent, for the owner or its PM."""
        return self.update(agent_id, paused=HELD_BY_ROBIN if by == "robin" else HELD_BY_PM, paused_chains=[])

    def thread_hint(self, thread_id, caller=None):
        """A line for a doorbell: why TAKAMA cut the last turn short, and how to address people in a room."""
        cut = (self.agents().get(caller) or {}).get("cut")
        cut = (" TAKAMA ended your last turn because " + cut + ". See what is already done before you go on."
               if cut else "")
        room = self.room(thread_id)
        if room is None:
            return cut + (group.HINT if thread_id == group.thread(self) else "")
        lead = self.book.names.get(room.get("lead") or "", "the lead")
        hint = (' It is the room "' + room["title"][:80] + '": write @name to address a member; a plain message '
                "goes to " + lead + ", and a reply to its author.")
        return cut + hint

    # -- attachments and worlds --------------------------------------------------------------------

    def _attachments(self, items):
        """Checked attachment records: a vault file, optionally a region, a time or a passage."""
        if not isinstance(items, list) or len(items) > MAX_ATTACHMENTS:
            raise ToolError("attach at most " + str(MAX_ATTACHMENTS) + " files")
        out = []
        for item in items:
            if not isinstance(item, dict):
                raise ToolError("an attachment is {path, region?, time?, quote?}")
            path = item.get("path")
            if not isinstance(path, str) or not path or path.startswith("/") or len(path) > 1000:
                raise ToolError("an attachment's path is vault-relative")
            normalized = posixpath.normpath(path)
            if normalized != path or normalized.startswith(".."):
                raise ToolError("an attachment's path is vault-relative and normalized")
            if self.vault is not None and not (self.vault / normalized).is_file():
                raise ToolError("no such file: " + path)
            record = {"path": normalized}
            region = item.get("region")
            if region is not None:
                if not (isinstance(region, list) and len(region) == 4 and
                        all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in region)):
                    raise ToolError("a region is [x, y, width, height] as fractions of the image")
                record["region"] = [round(float(v), 4) for v in region]
            time_at = item.get("time")
            if time_at is not None:
                if not isinstance(time_at, (int, float)) or isinstance(time_at, bool) or not 0 <= time_at < 86400:
                    raise ToolError("a time is seconds into the video")
                record["time"] = round(float(time_at), 3)
            quote = item.get("quote")
            if quote is not None:
                if not isinstance(quote, str) or not 1 <= len(quote.strip()) <= 500:
                    raise ToolError("a passage is 1-500 characters")
                record["quote"] = " ".join(quote.split())
            out.append(record)
        return out

    def add_world(self, world, folder, *, name=None, planet=None):
        record = {"id": world, "folder": str(folder)}
        if name is not None:
            record["name"] = name
        if planet is not None:
            record["planet"] = planet
        self.store.commit({"worlds": {world: record}})
