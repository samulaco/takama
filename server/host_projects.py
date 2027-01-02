"""Host, projects: what Main may do with worlds and files, and the cards that ask the owner first."""
from __future__ import annotations

import time

from agents import charter as charter_mod
from work import designos
from studio import project_facts
from server import owner_api
from core import studio_base
from work import worlds as worlds_mod
from server.host_base import MAIN_AGENT_ID


class Projects:
    """The part of ``Host`` for Main's work on projects and files."""

    # -- Main organises worlds and files -----------------------------------------------------------

    def main_tool(self, caller, name, args):
        s, vault = self.studio, self.vault
        if vault is None:
            raise studio_base.ToolError("TAKAMA has no vault here")
        if name == "designos":
            return designos.overview(s, vault)
        # Main never lists the owner's private folders
        if name == "projects":
            return {"projects": [p for p in owner_api.list_projects(s, vault)["projects"]
                                 if not worlds_mod.is_private(vault, p["folder"])]}
        if name == "open_project":
            world_id, opened = worlds_mod.open_project(s, vault, args.get("folder"), parent=args.get("parent"), by="Main")
            self.refresh_marked()
            record = s.store.tables["worlds"][world_id]
            return {"world": world_id, "name": record.get("name"), "folder": record.get("folder"),
                    "inside": record.get("parent"), "opened": opened,
                    "next": "Give it a PM with propose_agent (role pm, this world id) if it has none."}
        if name == "organize_world":
            changes = {k: args[k] for k in ("name", "parent", "planet", "color") if k in args}
            record = worlds_mod.edit_world(s, args.get("world"), changes, by="Main")
            self.refresh_marked()
            return {"world": args.get("world"), "name": record.get("name"), "inside": record.get("parent"),
                    "planet": record.get("planet"), "color": record.get("color")}
        if name == "close_world":
            record = worlds_mod.open_world(s, args.get("world"))
            reason = " ".join(str(args.get("reason") or "").split())[:300]
            seats = [a["name"] for a in list(s.agents().values()) if a.get("world") == args.get("world") and not a.get("retired")]
            question = ("Close " + (record.get("name") or args.get("world")) + "?" + (" " + reason if reason else "") +
                        (" Its seats stop: " + ", ".join(seats) + "." if seats else "") +
                        " Its folder and conversations stay.")
            desk = s.desk_thread()
            s.book.join(desk, caller)
            entry = s.post(caller, desk, question, to=[studio_base.ROBIN], kind="decision",
                           extra={"options": [worlds_mod.CLOSE_IT, worlds_mod.KEEP_IT], "close_world": args.get("world")})
            return {"asked": entry["id"], "note": "Robin decides on a card; the world closes only if Robin says so."}
        if name == "project_status" and not args.get("project"):
            return self.open_now()
        if name == "project_status":
            status = worlds_mod.project_status(s, vault, args.get("project"))
            world = project_facts.world_of(s, vault, args.get("project"))
            if world is not None:
                status["project"] = project_facts.project_facts(self, world)
                status["say"] = ("Answer from the PM's handoff, the ledger, the run and the cards here, and say how "
                                 "recent they are. What only the PM can know, ask it in a line.")
            return status
        if name == "move_file":
            return worlds_mod.move_path(s, vault, args.get("path"), args.get("to"), by="Main")
        if name == "copy_file":
            return self.ask_to_copy(caller, args)
        return worlds_mod.trash_path(s, vault, args.get("path"), by="Main")

    def open_now(self):
        """Every project on one line, for Main, with what waits for the owner, and what agents wait for from each other."""
        worlds, entries = self.studio.store.tables.get("worlds", {}), self.studio.store.tables.get("thread_entries", {})
        shut = {w for w, r in worlds.items() if r and r.get("folder") and w != "desk" and worlds_mod.is_private(self.vault, r["folder"])}
        name = lambda w: (worlds.get(w) or {}).get("name") or ("Main" if w in (None, "desk") else w)
        who = lambda a: (self.studio.agents().get(a) or {}).get("name") or "TAKAMA"
        says = {"decision": "asks Robin to decide", "report_need": "needs something from Robin", "launch": "asks to start someone",
                "held": "is on hold", "failed": "stopped after an error", "unanswered": "got no answer from ", "away": "isn't answering",
                "terminal": "has a question open in its terminal"}
        waits = []
        for n in self.robin_state()["needs"]:
            if n["world"] not in shut:
                waits.append({"project": name(n["world"]), "who": who(n["agent"]), "what": says.get(n["kind"], "waits") + n.get("asked_names", ""),
                              "about": n["title"], "since": n.get("at") or (entries.get(n.get("entry")) or {}).get("at")})
        asks = [{"project": name(q["world"]), "who": q["name"], "asked": q["asked"], "about": " ".join(q["text"].split())[:140], "since": q["at"],
                 "reminded": q["reminded"]} for q in self.questions.between() if q["world"] not in shut]
        lines = {(r.get("name") or w): project_facts.line(self, w) for w, r in worlds.items()
                 if r and w != "desk" and not r.get("closed") and w not in shut}
        return {"projects": lines, "waiting_for_robin": waits, "between_agents": asks,
                "note": "Robin answers the first list under Waiting for you. The second may still settle by itself; what doesn't reaches Robin there."}

    # -- copy into a project, on the owner's card --------------------------------------------------

    def ask_to_copy(self, caller, args):
        """Ask the owner to approve a copy. Nothing is copied until he answers this card, and only what it named."""
        s = self.studio
        plan = worlds_mod.copy_plan(s, self.vault, args.get("path"), args.get("to"))
        reason = " ".join(str(args.get("reason") or "").split())[:300]
        desk = s.desk_thread()
        s.book.join(desk, caller)
        entry = s.post(caller, desk, worlds_mod.copy_question(s, plan) + (" Why: " + reason if reason else ""),
                       to=[studio_base.ROBIN], kind="decision", extra={"options": [worlds_mod.COPY_IT, worlds_mod.DONT_COPY]})
        s.store.commit({"copy_requests": {entry["id"]: {**plan, "status": "asked", "by": caller, "at": time.time()}}})
        return {"asked": entry["id"], "files": plan["files"], "bytes": plan["bytes"],
                "note": "Robin decides on a card; nothing is copied unless the answer is Copy it. TAKAMA tells you the result."}

    def _copy_decided(self, entry_id, request, text):
        s = self.studio
        if request.get("status") != "asked":
            return
        if text != worlds_mod.COPY_IT:
            s.store.commit({"copy_requests": {entry_id: {**request, "status": "declined"}}})
            return
        s.store.commit({"copy_requests": {entry_id: {**request, "status": "copying"}}})

        def run():
            asker = request.get("by") or MAIN_AGENT_ID
            try:
                done = worlds_mod.copy_path(s, self.vault, request, by="Main")
                status = "copied"
                line = ("TAKAMA copied " + done["copied"] + " to " + done["to"] + " (" + worlds_mod.size_words(done["bytes"])
                        + "), as Robin approved. The original is unchanged; Robin can undo the copy from the activity line.")
            except studio_base.ToolError as exc:
                status = "refused"
                line = "TAKAMA did not copy " + request["from"] + ". " + str(exc)
                s.note(("Copy of " + request["from"] + " refused: " + str(exc))[:200])
            except Exception as exc:
                status = "failed"
                line = "TAKAMA could not copy " + request["from"] + " (" + type(exc).__name__ + "). The original is unchanged."
                s.note(line[:200])
            s.store.commit({"copy_requests": {entry_id: {**request, "status": status}}})
            try:
                s.host_line(s.desk_thread(), line, [asker])
            except Exception:
                pass

        self.copy_runner(run)

    # -- closing a world, and cards the owner answered ---------------------------------------------

    def _stop_for_close(self, agent):
        with self.studio.lifecycle(agent["id"]):
            problems = self._stop_agent(self.studio.agent(agent["id"]))
        if problems:
            raise studio_base.Conflict(agent["name"] + " did not stop: " + "; ".join(problems) + ". The world stays open.")

    def close_world(self, world_id, by="Robin"):
        return worlds_mod.close_world(self.studio, world_id, self._stop_for_close, by=by)

    def _decided(self, record, text):
        """Apply the host action named by a card the owner answered."""
        if record.get("worker_card"):
            self.workers.decided(record, text)
        if record.get("run_request"):
            self.keeper.run_decided(record, text)
        if record.get("signal"):
            self.signals.decided(record, text)
        if record.get("close_world") and text == worlds_mod.CLOSE_IT:
            self.close_world(record["close_world"])
        request = self.studio.store.tables.get("copy_requests", {}).get(record.get("id"))
        if request is not None and record.get("from") == request.get("by"):
            self._copy_decided(record["id"], request, text)

    # -- a new project -----------------------------------------------------------------------------

    def propose_project(self, caller, args):
        """Main starts a new project from a template, then its PM, without a card when the owner's charter allows both.
        The Projects Hub link stays the owner's to add."""
        me = self.studio.agent(caller)
        if me["role"] != "main":
            raise studio_base.ToolError("only Main starts new projects")
        if not self.charter.allows("project_from_template"):
            raise studio_base.ToolError("Robin's charter doesn't let a new project start without Robin's yes: ask with request_decision")
        name_key = " ".join(str(args.get("name") or "").split()).casefold()
        same = [p["folder"] for p in owner_api.list_projects(self.studio, self.vault)["projects"]
                if p["name"].casefold() == name_key]
        if same:
            raise studio_base.ToolError("a project named " + str(args.get("name")) + " already exists at " + same[0]
                                       + ": open it with open_project instead of making a blank copy")
        template_id = args.get("template")
        ids = [t["id"] for t in owner_api.templates()["templates"]]
        if template_id not in ids:
            raise studio_base.ToolError("name a template: " + ", ".join(ids))
        provider = args.get("provider")
        self._unknown_provider(provider)
        model = self._validated_model(provider, args.get("model"))
        world = owner_api.create_project(self.studio, self.vault, args.get("name"), args.get("about"),
                                       template_id=template_id)
        self.studio.ensure_project_room(world["id"])
        self.studio.note("Main created the project " + world["name"] + " from the " + template_id
                         + " template (no card: " + charter_mod.RULES["project_from_template"] + ")", agent=caller,
                         world=world["id"])
        chosen = owner_api.template(template_id)
        lead = self.launches.propose(caller, {"role": "pm", "name": world["name"] + " PM", "world": world["id"], "provider": provider,
                                              "model": model, "task": owner_api.lead_task(world["name"], args.get("about"), chosen)})
        return {"world": world["id"], "name": world["name"], "folder": world["folder"], "lead": lead}
