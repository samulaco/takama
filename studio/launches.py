"""Launch requests: Main proposes a project lead, a lead proposes a worker, and the owner approves on a card.

A request is a frozen revision: an edit makes a new one, and an approval must name the current one.
Approving twice starts once, because the agent id comes from the request id.
A worker's write access lies inside its PM's, and a PM's inside its project folder.
"""
from __future__ import annotations

import hashlib
import posixpath
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

from studio import launch
from work import koma_kit
from core import messaging
from agents import packets
from agents import provider_registry
from agents import providers
from core import studio_base
from core import write_scope

OPEN = ("proposed",)
MAX_TASK = 4000
FIELDS = ("role", "name", "world", "parent", "provider", "model", "grant", "task", "persona", "context",
          "koma", "koma_requested")   # what a request holds; the rest is ignored


def _now():
    return datetime.now(timezone.utc).isoformat()


def agent_id_for(request_id):
    return "agt_" + hashlib.sha256(request_id.encode()).hexdigest()[:16]


def _norm(path):
    if not isinstance(path, str) or not path.strip():
        raise studio_base.ToolError("grant paths must be non-empty, vault-relative strings")
    clean = posixpath.normpath(path.strip().strip("/"))
    if clean.startswith("..") or clean.startswith("/") or clean == ".":
        raise studio_base.ToolError("grant path must stay inside the vault: " + path)
    return clean


def _slug(name):
    return re.sub(r"[^A-Za-z0-9]+", "-", str(name or "")).strip("-")[:40] or "worker"


def _inside(path, roots):
    return any(path == root or path.startswith(root.rstrip("/") + "/") for root in roots)


class LaunchBook:
    """The launch requests, table ``launches``."""
    def __init__(self, studio, vault):
        self.studio = studio
        self.vault = Path(vault) if vault is not None else None
        self.lock = threading.Lock()
        self.auto = None  # set by the host: (record, proposer) -> rule or None

    def _table(self):
        return self.studio.store.tables.get("launches", {})

    def get(self, request_id):
        record = self._table().get(request_id)
        if record is None:
            raise studio_base.ToolError("unknown launch request")
        return record

    @staticmethod
    def _draft(request, proposer):
        """The first revision of a request, not saved yet."""
        now = _now()
        return {"id": messaging.new_id("lnc"), "revision": 1, "status": "proposed", "request": request,
                "proposer": proposer, "created_at": now, "updated_at": now, "agent": None, "error": None}

    def _project_root(self, world):
        """A world's vault-relative folder, or None outside the vault, where nothing may be written."""
        record = self.studio.store.tables.get("worlds", {}).get(world)
        if record is None:
            raise studio_base.ToolError("unknown world " + str(world))
        if self.vault is None:
            return None
        try:
            return Path(record["folder"]).resolve().relative_to(self.vault.resolve()).as_posix()
        except ValueError:
            return None

    # -- proposing ---------------------------------------------------------------------------------

    def propose(self, caller, args):
        """An agent asks for a seat: a card for the owner, unless ``auto`` starts it. Main never messages a PM, so what the owner
        told Main about the project goes in the PM's first task."""
        me = self.studio.agent(caller)
        role = args.get("role")
        if me["role"] == "main" and role == "pm":
            world, parent = args.get("world"), caller
            if world == "desk":
                raise studio_base.ToolError("a PM works inside a project world, not the desk")
        elif me["role"] == "pm" and role == "worker":
            world, parent = me["world"], caller
        else:
            raise studio_base.ToolError("propose_agent follows the hierarchy: Main proposes PMs; a PM proposes its own workers")
        request = self._validated(role=role, name=args.get("name"), world=world, parent=parent,
                                  provider=args.get("provider"), model=args.get("model"),
                                  grant=args.get("grant"), task=args.get("task"), persona=args.get("persona"),
                                  context=args.get("context"),
                                  koma_requested=args.get("koma") is True)
        if me["role"] == "main" and role == "pm":
            lines = self.studio.main_lines_for(world)
            if lines and len(request["task"]) + len(lines) <= MAX_TASK:
                request["task"] += lines
        record = self._draft(request, caller)
        request_id = record["id"]
        with self.lock:
            same = self._same(world, request["name"])
            if same is not None:
                return same
            self.studio.store.commit({"launches": {request_id: record}})
        rule = self.auto(record, me) if self.auto is not None else None
        if rule:
            return {"request": request_id, "revision": 1, "status": "launching", "no_card": rule}
        desk = self.studio.desk_thread()
        self.studio.book.join(desk, caller)
        self.studio.post(caller, desk, "Proposed: start " + request["name"] + " (" + role + ") for " + world
                         + (". It asks for Koma's video tools; only you can turn them on." if request.get("koma_requested") else "")
                         + ". Approve or change it on the card.", to=[studio_base.ROBIN], kind="launch",
                         extra={"request": request_id})
        return {"request": request_id, "revision": 1, "status": "proposed"}

    def _same(self, world, name):
        """The waiting, starting or running seat with this name in this project, as the proposer's answer, or None."""
        key = name.strip().casefold()
        for record in self._table().values():
            req = record["request"]
            if req["world"] == world and req["name"].strip().casefold() == key and record["status"] in ("proposed", "launching"):
                return {"request": record["id"], "revision": record["revision"], "status": record["status"],
                        "duplicate": "already " + ("waiting on Robin's card" if record["status"] == "proposed" else "starting")}
        for agent in self.studio.agents().values():
            if agent.get("world") == world and agent["name"].strip().casefold() == key and not agent.get("failed"):
                return {"agent": agent["id"], "status": "resting" if agent.get("stopped") else "running",
                        "duplicate": "a seat with this name is already in the project: message it (a resting seat wakes)"}
        return None

    def propose_by_robin(self, world, provider, model, task, *, name=None):
        """The owner asks for a project's lead himself. It still waits on a card. Its parent is Main when there is one, and it is
        named after its project."""
        if world in (None, "desk"):
            raise studio_base.ToolError("a lead works inside a project world")
        if name is None:
            record = self.studio.store.tables.get("worlds", {}).get(world) or {}
            name = (record.get("name") or world) + " PM"
        request = self._validated(role="pm", name=name, world=world, parent=self.studio.main_id(), provider=provider,
                                  model=model, grant=None, task=task)
        record = self._draft(request, studio_base.ROBIN)
        with self.lock:
            for prior in self._table().values():
                planned = prior["request"]
                if planned["world"] == world and planned["role"] == "pm" and prior["status"] in ("proposed", "launching"):
                    return {"request": prior["id"], "revision": prior["revision"], "status": prior["status"]}
            self.studio.store.commit({"launches": {record["id"]: record}})
        self.studio.note("Robin asked for a lead for " + world + "; approve it on the card", world=world)
        return {"request": record["id"], "revision": 1, "status": "proposed"}

    def propose_media(self, parent, provider, task, *, movie=False):
        """The owner asks for a media helper. It always goes to a card, even on an auto-start plan."""
        lead = self.studio.agent(parent)
        if lead["role"] != "pm" or lead.get("retired") or lead.get("stopped") or lead.get("failed"):
            raise studio_base.ToolError("Start a project lead before requesting a media helper.")
        world = lead["world"]
        name = "Video editor" if movie else "Media scout"
        request = self._validated(role="worker", name=name, world=world, parent=parent,
                                  provider=provider, model=None, grant=None, task=task,
                                  context="minimal", koma_requested=movie)
        record = self._draft(request, studio_base.ROBIN)
        with self.lock:
            same = self._same(world, name)
            if same:
                raise studio_base.ToolError(name + " already exists. Check the Inbox or message the existing helper.")
            self.studio.store.commit({"launches": {record["id"]: record}})
        return {"request": record["id"], "revision": 1, "status": "proposed"}

    def _validated(self, *, role, name, world, parent, provider, model, grant, task, persona=None,
                   context=None, koma=False, koma_requested=False):
        """A clean request from what was asked, or a ToolError that says what is wrong."""
        if context is not None and context not in packets.BUDGETS:
            raise studio_base.ToolError("context must be one of: " + ", ".join(packets.BUDGETS))
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 40:
            raise studio_base.ToolError("name must be 1-40 characters")
        if provider == "gemini" and role != "worker":
            raise studio_base.ToolError("a Gemini seat can only be a worker: agy's print mode cannot call TAKAMA's "
                                       "tools, so TAKAMA posts its replies for it")
        if persona is not None and persona not in launch.PRESETS:
            raise studio_base.ToolError("persona must be one of: " + ", ".join(launch.PRESETS))
        try:
            provider_registry.require(provider)
        except provider_registry.UnknownProvider as exc:
            if isinstance(provider, str) and provider in provider_registry.disabled():
                raise studio_base.ToolError(provider + " is switched off in TAKAMA (providers.json); choose another brand")
            raise studio_base.ToolError(str(exc))
        if provider_registry.only_explorer(provider):
            raise studio_base.ToolError(provider + " works for Hotaru only; choose another brand")
        if koma not in (True, False, None):
            raise studio_base.ToolError("koma must be true or false")
        if koma or koma_requested:
            why = koma_kit.refusal(role, provider)
            if why:
                raise studio_base.ToolError(why)
        if model is not None and not provider_registry.valid_model(model):
            raise studio_base.ToolError(provider_registry.MODEL_RULE)
        if not isinstance(task, str) or not 1 <= len(task.strip()) <= MAX_TASK:
            raise studio_base.ToolError("task must be 1-" + str(MAX_TASK) + " characters")
        paths = sorted({_norm(p) for p in (grant or [])})
        if role == "pm":
            root = self._project_root(world)
            if paths and (root is None or not all(_inside(p, [root]) for p in paths)):
                raise studio_base.ToolError("a PM's write access must lie inside its project folder")
            if root is not None:
                # Always with TAKAMA/, where its handoff is
                paths = sorted(set(paths) | {root + "/TAKAMA"}) if paths else [root]
        else:
            parent_grant = self.studio.agent(parent).get("grant") or []
            if not paths and parent_grant:
                # No folder named: its own exploration folder
                root = self._project_root(world)
                base = root if root is not None and root in parent_grant else parent_grant[0]
                paths = [base + "/Exploration/" + _slug(name)]
            if paths and not all(_inside(p, parent_grant) for p in paths):
                raise studio_base.ToolError("a worker's write access must lie inside its PM's")
        # A folder inside a wider one adds nothing
        paths = [p for p in paths if not any(p != q and p.startswith(q + "/") for q in paths)]
        for path in paths if self.vault is not None else []:
            link = write_scope.link_in(self.vault, path)
            if link is not None:
                raise studio_base.ToolError("write access cannot pass through a link: " + link)
        return {"role": role, "name": name.strip(), "world": world, "parent": parent, "provider": provider,
                "model": model, "grant": paths or None, "task": task.strip(), "persona": persona,
                "context": context,
                **({"koma": True} if koma else {}), **({"koma_requested": True} if koma_requested else {})}

    # -- the owner decides -------------------------------------------------------------------------

    def _current(self, request_id, revision):
        """The request, if ``revision`` is still the one on screen."""
        record = self.get(request_id)
        if int(revision) != record["revision"]:
            raise studio_base.Conflict("this request changed (now revision " + str(record["revision"])
                                      + "); review it again")
        return record

    def revise(self, request_id, revision, changes):
        with self.lock:
            record = self._current(request_id, revision)
            if record["status"] not in OPEN:
                raise studio_base.Conflict("this request is already " + record["status"])
            merged = {**{k: v for k, v in record["request"].items() if k in FIELDS}, **{k: v for k, v in (changes or {}).items()
                                              if k in ("provider", "model", "grant", "task", "name", "persona", "koma")}}
            request = self._validated(**merged)
            updated = {**record, "request": request, "revision": record["revision"] + 1, "updated_at": _now()}
            self.studio.store.commit({"launches": {request_id: updated}})
            return updated

    def decline(self, request_id, revision):
        with self.lock:
            record = self._current(request_id, revision)
            if record["status"] == "declined":
                return record
            if record["status"] not in OPEN:
                raise studio_base.Conflict("this request is already " + record["status"])
            updated = {**record, "status": "declined", "updated_at": _now()}
            self.studio.store.commit({"launches": {request_id: updated}})
        self.studio.note("Robin declined " + record["request"]["name"], agent=record["proposer"],
                         world=record["request"]["world"])
        return updated

    def begin_approval(self, request_id, revision, *, by="robin"):
        """Mark the request approved, once. Returns ``(record, first)``; only the call with ``first`` True may start the launch.
        ``by`` is the owner or the charter rule."""
        with self.lock:
            record = self.get(request_id)
            if record["status"] in ("launching", "launched") and int(revision) == record["revision"]:
                return record, False
            record = self._current(request_id, revision)
            if record["status"] not in OPEN:
                raise studio_base.Conflict("this request is already " + record["status"])
            updated = {**record, "status": "launching", "agent": agent_id_for(request_id),
                       "approved_at": _now(), "approved_by": by, "updated_at": _now()}
            self.studio.store.commit({"launches": {request_id: updated}})
            return updated, True

    def finish(self, request_id, *, error=None):
        record = self.get(request_id)
        updated = {**record, "status": "failed" if error else "launched", "error": error, "updated_at": _now()}
        self.studio.store.commit({"launches": {request_id: updated}})
        return updated

    def recover(self):
        """On host start: a launch cut off halfway fails with a reason and is never retried. Returns the ids changed."""
        changed = []
        for request_id, record in list(self._table().items()):
            if record["status"] != "launching":
                continue
            agent = self.studio.agents().get(record.get("agent") or "")
            if agent and agent.get("session"):
                self.finish(request_id)
            else:
                self.finish(request_id, error="the host stopped during this launch; approve a new request to retry")
                if agent:
                    self.studio.update(agent["id"], failed="launch interrupted")
            changed.append(request_id)
        return changed

    def view(self):
        """Requests for the page, newest first."""
        out = []
        for record in self._table().values():
            request = record["request"]
            out.append({"id": record["id"], "revision": record["revision"], "status": record["status"],
                        "proposer": record["proposer"],
                        "proposer_name": self.studio.book.names.get(record["proposer"], record["proposer"]),
                        **request, "agent": record.get("agent"), "error": record.get("error"),
                        "card_note": providers.HermesCLI.CARD_NOTE if request.get("provider") == "hermes" else None,
                        "created_at": record["created_at"], "updated_at": record["updated_at"]})
        return sorted(out, key=lambda r: r["updated_at"], reverse=True)[:30]
