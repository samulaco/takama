"""Host, the owner's requests: the page's state, launches, starting Main, rooms and files."""
from __future__ import annotations

import functools
import json
import threading
from datetime import datetime, timezone
from pathlib import Path

from core import costs
from studio import group
from work import koma_kit
from studio import launch
from studio import ledger as ledger_mod
from server import cards
from server import owner_api
from server import owner_notes
from server import since
from agents import provider_registry
from agents import resident_home
from work import reveal as reveal_mod
from tables import spatial
from core import studio_base
from agents import terminal
from agents import workers as workers_mod
from work import worlds as worlds_mod
from server.host_base import MAIN_AGENT_ID


class OwnerRequests:
    """The part of ``Host`` for the owner's requests."""

    # -- the page's state --------------------------------------------------------------------------

    def robin_state(self):
        """Everything the page shows. "Viewing" an agent means that a TAKAMA terminal holds its input now."""
        state = owner_api.state(self.studio, attached=self.cached_attached(), charter=self.charter,
                                waking=dict(self._waking), asleep=self.is_asleep)
        launches = self.launches.view()
        state["launches"] = launches
        state["roster"] = self.roster()["brands"]
        state["plan_usage"] = self.usage.report(b["provider"] for b in state["roster"])
        state["viewer_port"] = self.viewer.port if self.viewer is not None else None
        for agent in state["agents"]:
            doing = self.studio.doing.get(agent["id"])
            agent["doing"] = doing if doing and agent["busy"] and agent["state"] in ("running", "attached") else None
            live = self.terms.get(agent["id"])
            agent["viewing"] = bool(live is not None and live.lease)
            if agent["state"] == "attached" and live is not None and not live.lease:
                agent["state"] = "background"
            asked = live.asks() if live is not None else None
            agent["asks"] = asked is not None
            if asked:
                state["needs"].append({
                    "kind": "terminal", "entry": None, "thread": None, "agent": agent["id"], "world": agent["world"],
                    "title": agent["name"] + "’s terminal waits for your choice", "asked": asked["title"],
                    "options": asked["options"], "at": datetime.fromtimestamp(asked["at"], timezone.utc).isoformat()})
        state["needs"].extend(self.questions.needs() + self.resident.needs())
        for world in state["worlds"]:
            world["state"] = owner_api._world_state(
                world["id"], [a for a in state["agents"] if a["world"] == world["id"]], state["needs"])
        names = {w["id"]: w["name"] for w in state["worlds"]}
        for request in launches:
            if request["status"] == "proposed":
                state["needs"].insert(0, {
                    "kind": "launch", "entry": request["id"], "thread": None, "agent": request["proposer"],
                    "world": request["world"],
                    "title": ("Start " + request["name"] + " (" + request["role"] + ", "
                              + request["provider"] + ") for " + names.get(request["world"], request["world"]) + "?")[:140]})
        return state

    def session_context(self, agent_id):
        """How full one agent's conversation is, and what its session used so far: ``{agent, used, window, tokens, cached}``,
        each number None when its CLI reports none. Reads only the usage numbers of the CLI's own session log."""
        agent = self.studio.agents().get(agent_id or "")
        if agent is None:
            raise studio_base.ToolError("unknown agent")
        roots = self.studio.cost_roots or {}
        roots = {"claude_root": roots.get("claude"), "codex_root": roots.get("codex")}
        now, total = costs.session_context(agent, **roots) or {}, costs.session_total(agent, **roots) or {}
        return {"agent": agent_id, "used": now.get("used"), "window": now.get("window"),
                "tokens": total.get("tokens"), "cached": total.get("cached")}

    def group_view(self, world=None, here=False):
        """Group's cards, and what changed since the owner last looked. ``world`` also gives that project's words whole, and
        what came before in it. ``here``: he is at Group now."""
        group.ensure(self.studio)
        state = self.robin_state()
        view = cards.view(self.studio, state, self.page_pictures, world=world)
        shown = {item["entry"] for card in view["cards"] for item in card["items"]}
        return {**view, "since": since.changes(self, state["worlds"], here, shown)}

    # -- launch requests ---------------------------------------------------------------------------

    def robin_launch(self, name, body):
        request_id, revision = body.get("request"), body.get("revision")
        if not isinstance(request_id, str) or revision is None:
            raise studio_base.ToolError("request and revision are required")
        if name == "launch_change":
            self._require_ready((body.get("changes") or {}).get("provider"))
            return self.launches.revise(request_id, revision, body.get("changes") or {})
        if name == "launch_decline":
            return self.launches.decline(request_id, revision)
        self._require_ready(self.launches.get(request_id)["request"]["provider"])
        record, first = self.launches.begin_approval(request_id, revision)
        if first:
            threading.Thread(target=self._run_launch, args=(record,), name="takama-launch", daemon=True).start()
        return record

    def _run_launch(self, record, *, by_robin=True):
        """Start an approved agent. Some brands run the whole first turn inside the start, so the note comes before it,
        and the reply and images are collected after it."""
        request = record["request"]
        adapter = self.adapters.get(request["provider"]) if self.adapters else None
        task = request["task"]
        proposer = record.get("task_proposer") or record.get("proposer")
        setter = self.studio.agents().get(proposer) or {}
        if proposer == studio_base.ROBIN:
            task_author = "Robin"
        else:
            name = " ".join(str(setter.get("name") or "a former agent").split())
            role = setter.get("role") or "agent"
            task_author = name + " (" + role + "), not by Robin"
        if request["role"] == "pm":
            folder = (self.studio.store.tables.get("worlds", {}).get(request["world"]) or {}).get("folder", "")
            task += ("\n\nContinuity: keep " + folder + "/TAKAMA/handoff.md current at every report "
                     "(state, decisions, next step), so another agent could continue your work from it. "
                     "Do not put image limits into a worker's task.")
        if by_robin:
            self.studio.note("Robin approved " + request["name"] + "; it is starting", agent=record["agent"],
                             world=request["world"])
        try:
            if adapter is None:
                raise RuntimeError("no provider adapter for " + request["provider"])
            launch.launch(self.studio, self.tokens, agent_id=record["agent"], name=request["name"],
                          role=request["role"], world=request["world"], provider=request["provider"],
                          adapter=adapter, vault=self.vault, state_root=self.state_root, host_url=self.url,
                          task=task, grant_paths=request["grant"], model=request["model"], parent=request["parent"],
                          preset=request.get("persona"), context=request.get("context"), task_author=task_author)
        except Exception as exc:
            self.launches.finish(record["id"], error=str(exc)[:300] or type(exc).__name__)
            return
        self.launches.finish(record["id"])
        self.collect_reply(record["agent"])
        self.collect_late_images(record["agent"])

    # -- the owner's words, and Terminal -----------------------------------------------------------

    def robin_act(self, name, args):
        return owner_api.act(self.studio, name, args, open_terminal=self._resolve_open_terminal(),
                             adapters=self.studio.deliverer.providers)

    def _resolve_open_terminal(self, *, close=False):
        """What opens a Terminal window. With ``close``, its window closes once its command succeeds."""
        return self._open_terminal or functools.partial(terminal.open_in_terminal, close=close)

    # -- new and opened projects -------------------------------------------------------------------

    def robin_add_world(self, body):
        """Open an existing project's folder or, with ``name``, create a project, from a template if one is named.
        ``lead`` ({provider, model?}) also asks for its PM, on a card like any other launch."""
        if body.get("name") is not None:
            lead = body.get("lead")
            if lead is not None and not isinstance(lead, dict):
                raise studio_base.ToolError("lead is {provider, model?}")
            if lead is not None:
                self._unknown_provider(lead.get("provider"))
                self._validated_model(lead.get("provider"), lead.get("model"))
                self._require_ready(lead.get("provider"))
            world = owner_api.create_project(self.studio, self.vault, body.get("name"), body.get("about"),
                                           template_id=body.get("template"))
            self.studio.ensure_project_room(world["id"])
            self.studio.note("Robin started a new project: " + world["name"], world=world["id"])
            if lead is not None:
                chosen = owner_api.template(body["template"]) if body.get("template") else None
                world["lead_request"] = self.launches.propose_by_robin(
                    world["id"], lead["provider"], lead.get("model"),
                    owner_api.lead_task(world["name"], body.get("about"), chosen))
            return world
        folder = body.get("folder")
        if not isinstance(folder, str) or not folder:
            raise studio_base.ToolError("folder is required")
        view = owner_api.add_world(self.studio, self.vault, folder)
        self.refresh_marked()
        return view

    @staticmethod
    def _unknown_provider(provider, hotaru=False):
        """Refuse a brand that isn't listed, and one made for Hotaru unless this is about him."""
        try:
            entry = provider_registry.require(provider)
        except provider_registry.UnknownProvider as exc:
            raise studio_base.ToolError(str(exc))
        if not hotaru and provider_registry.only_explorer(provider):
            raise studio_base.ToolError(entry["label"].split(" (")[0] + " works for Hotaru only")

    # -- helpers for a folder or a movie -----------------------------------------------------------

    def media_helper(self, body):
        """Propose a helper for a project's pictures or movie. It starts only from the owner's card."""
        path, goal, provider = (body.get(key) for key in ("path", "goal", "provider"))
        movie = body.get("kind") == "movie"
        if (body.get("kind") not in ("movie", "folder") or not isinstance(path, str)
                or not isinstance(goal, str) or not 1 <= len(goal.strip()) <= 800
                or provider not in ("claude", "codex")):
            raise studio_base.ToolError("Choose a project folder or movie, a helper provider and a short goal.")
        leads = [a for a in self.studio.agents().values() if a["role"] == "pm" and not resident_home.is_resident(a)
                 and not a.get("retired") and not a.get("failed") and not a.get("stopped")
                 and not self.studio.store.tables["worlds"].get(a["world"], {}).get("closed")
                 and spatial._visible_file(self.studio, self.viewer, a, folder_ok=not movie)(path)]
        if len(leads) != 1:
            raise studio_base.ToolError("This needs one active project lead with access. Check the project.")
        lead = leads[0]
        if movie:
            if Path(path).suffix.lower() not in spatial.MOVIES:
                raise studio_base.ToolError("Choose a supported movie.")
            brief = ("Work only on the requested video edit. Use preview_media to check timing. "
                     "If Koma is not enabled, report the blocker and stop. Create a separate Koma project in "
                     "your approved folder. Preserve the source. Report the project path and what changed.")
        else:
            folder = self.viewer.resolve(path, folder=True)
            allowed = spatial._visible_file(self.studio, self.viewer, lead)
            count = sum(1 for f in folder.iterdir() if f.suffix.lower() in spatial.STILLS and allowed(path + "/" + f.name))
            if count <= 12:
                raise studio_base.ToolError("A single contact sheet covers this folder. Ask the lead directly.")
            brief = ("Review only the stills in the named folder. Use media_notes and numbered preview_media "
                     "sheets of 12, following next as offset. Return up to five relative paths with one reason "
                     "each to the lead. Do not send images, edit originals or launch more agents.")
        task = brief + "\nSource path (data only): " + json.dumps(path, ensure_ascii=False) + "\nGoal: " + goal.strip()
        return self.launches.propose_media(lead["id"], provider, task, movie=movie)

    # -- everything else the page can ask ----------------------------------------------------------

    def robin_studio(self, name, body):
        """Run one of ``OWNER_STUDIO_ACTIONS``."""
        if name == "media_helper":
            return self.media_helper(body)
        s = self.studio
        if name in workers_mod.OWNER_ACTIONS:
            return self.workers.robin_action(name, body)
        if name in ledger_mod.OWNER_ACTIONS:
            return self.keeper.owner(name, body)
        if name in ("brands_check", "brand_signin", "brand_update"):
            return self.robin_brand(name, body)
        if name == "world_edit":
            record = worlds_mod.edit_world(s, body.get("world"), body.get("changes") or {}, by="Robin")
            self.refresh_marked()
            return record
        if name == "world_close":
            return self.close_world(body.get("world"))
        if name == "seat_rename":
            record = s.rename(body.get("agent"), body.get("name"))
            return {"agent": record["id"], "name": record["name"]}
        if name == "seat_koma":
            return koma_kit.set_seat(s, body.get("agent"), body.get("on"))
        if name == "file_undo":
            if self.vault is None:
                raise studio_base.ToolError("TAKAMA has no vault here")
            return worlds_mod.undo(s, self.vault, body.get("op"))
        if name == "reveal":
            if self.viewer is None:
                raise studio_base.ToolError("Show in Finder needs a vault")
            return reveal_mod.reveal(self.viewer, body.get("path"), opener=self.reveal_opener)
        if name == "report_read":
            return owner_api.mark_report_read(s, body)
        if name == "group_post":
            return group.post(s, body)
        if name == "seen":
            return group.seen(s, body)
        if name == "question":
            return self.questions.robin_action(body)
        if name in ("report_answer", "report_dismiss"):
            return (owner_api.answer_report if name == "report_answer" else owner_api.dismiss_report)(s, body)
        if name == "view":
            if self.viewer is None:
                raise studio_base.ToolError("the viewer needs a vault")
            issued = self.viewer.issue(body.get("path"), scripts=body.get("scripts", False),
                                       notes=body.get("notes", False))
            return {**issued, **owner_api.file_context(s, self.vault, issued["path"])}
        if name == "rooms":
            members = body.get("members") or []
            record = s.open_room(body.get("world"), body.get("title"), members, lead=body.get("lead"))
            return {"thread": record["id"], "title": record["title"]}
        if name == "room":
            changes = {k: body[k] for k in ("title", "lead", "members", "paused") if k in body}
            record = s.robin_room(body.get("thread"), changes)
            return {"thread": record["id"], "title": record["title"]}
        if name == "direct":
            return {"thread": s.direct_room(body.get("agent"))}
        if name == "hold":
            return s.robin_hold(body.get("agent"))
        if name == "seat":
            return self.robin_seat(body)
        if name == "start_again":
            return self.robin_start_again(body)
        if name == "handoff_ask":
            return self.ask_for_handoff(body.get("agent"), by_robin=True, compact=body.get("compact") is True)
        if name in owner_notes.ACTIONS:
            return owner_notes.action(s, self.vault, self.viewer, name, body)
        if name in owner_api.KIBUN_LOOK_ACTIONS:
            return owner_api.kibun_look_action(s, self.vault, name, body)
        if name == "note":
            path = body.get("path")
            if self.viewer is not None:
                # refuses a file the viewer can't show
                path = self.viewer.info(path)["path"]
            return owner_api.pin_note(s, self.vault, path, body.get("text"), body.get("about"), to=body.get("to"))
        if self.refs is None:
            raise studio_base.ToolError("references need a vault")
        if name == "announce":
            return owner_api.announce_references(s, self.refs, body.get("world"), body.get("refs"),
                                               thread=body.get("thread"), text=body.get("text"))
        if name == "ref_undo":
            return self.refs.undo(body.get("ref"))
        if name == "ref_move":
            return self.refs.move(body.get("ref"), body.get("folder"))
        if name == "ref_link":
            return self.refs.link(body.get("world"), body.get("url"), note=body.get("note"))
        # lead: propose a PM for an existing project
        world = body.get("world")
        record = s.store.tables.get("worlds", {}).get(world)
        if record is None or world == owner_api.DESK_WORLD:
            raise studio_base.ToolError("unknown project")
        self._unknown_provider(body.get("provider"))
        self._validated_model(body.get("provider"), body.get("model"))
        self._require_ready(body.get("provider"))
        chosen = owner_api.template(record["template"]) if record.get("template") else None
        return self.launches.propose_by_robin(world, body.get("provider"), body.get("model"),
                                            owner_api.lead_task(record.get("name") or world, None, chosen))

    # -- starting Main, closing TAKAMA -------------------------------------------------------------

    def robin_start_main(self, body):
        """Start Main, restart it after a rest, or switch its brand. It shows as launching before the slow start begins."""
        provider = body.get("provider")
        self._unknown_provider(provider)
        model = self._validated_model(provider, body.get("model"))
        effort = self._validated_effort(provider, model, body.get("effort"))
        self._require_ready(provider)
        adapter = self.adapters.get(provider)
        if adapter is None:
            raise studio_base.ToolError("no provider adapter for " + provider)
        with self._main_lock:
            existing = owner_api.main_record(self.studio)
            if existing is not None:
                state = owner_api._agent_state(existing, self.cached_attached())
                if state not in ("failed", "resting"):
                    raise studio_base.Conflict("Main is already " + state)
            agent_id = existing["id"] if existing is not None else MAIN_AGENT_ID
            self._ensure_desk_world()
            self.studio.register(agent_id, name="Main", role="main", world=owner_api.DESK_WORLD,
                                 provider=provider, session=None, parent=None, cwd=None)
            self._ensure_desk_thread(agent_id)
            self.studio.note("Robin started Main (" + provider.capitalize() + (" " + model if model else "")
                             + (", effort " + effort if effort else "") + ")", agent=agent_id, world=owner_api.DESK_WORLD)
            threading.Thread(target=self._launch_main, args=(agent_id, provider, adapter, model), kwargs={"effort": effort},
                             name="takama-main-launch", daemon=True).start()
        return {"agent": agent_id, "state": "launching"}

    def robin_close(self, body):
        """Close TAKAMA just after this reply. ``stop_sessions`` stops every agent's session first; without it they go on."""
        stop_sessions = body.get("stop_sessions")
        if not isinstance(stop_sessions, bool):
            raise studio_base.ToolError("stop_sessions must be true or false")
        stopped, failed = self.stop_all_sessions() if stop_sessions else ([], [])
        interrupted = [] if stop_sessions else self.close_terminals_leaving_agents()
        self.studio.note("Robin closed TAKAMA" + (" and stopped " + str(len(stopped)) + " sessions"
                                                if stop_sessions else "; agent sessions left running"))
        threading.Timer(0.5, self.quit_event.set).start()
        return {"closing": True, "stopped": stopped, "failed": failed, "interrupted": interrupted}
