"""Host, sessions: the terminals, stopping and restarting agents, and launching Main."""
from __future__ import annotations

import base64
import os
import time
from datetime import datetime
from pathlib import Path

from studio import launch
from server import owner_api
from agents import hermes_box
from agents import hermes_service
from agents import provider_registry
from agents import resident_home
from core import studio_base
from server.host_base import MAIN_MEMORY, MAIN_TASK, STANDING_STARTER, VIEWER_RE


class Sessions:
    """The part of ``Host`` for terminals, stops, restarts and Main's start."""

    # -- terminals inside TAKAMA -------------------------------------------------------------------

    def robin_term_open(self, body):
        """Open or reconnect to an agent's terminal and give this viewer the input lease. A reconnect never starts a
        second runtime."""
        agent_id, viewer = body.get("agent"), body.get("viewer")
        if not isinstance(viewer, str) or not VIEWER_RE.match(viewer):
            raise studio_base.ToolError("viewer must be 4-64 letters, digits, _ or -")
        agent = self.studio.agent(agent_id)
        live = self.terms.get(agent_id)
        if live is None:
            live = self._spawn_terminal(agent)
        else:
            live.redraw()
        live.take_lease(viewer)
        snapshot = live.read(live._start, wait=0)
        return {"agent": agent_id, "epoch": live.epoch, "start": snapshot["start"], "end": snapshot["end"],
                "lease": viewer}

    def _spawn_terminal(self, agent):
        """Start the terminal under the agent's lock: two processes never run on one session. A stopped Claude session is
        first resumed with its launch flags, since attaching alone would start it without its limits."""
        if agent.get("stopped") or agent.get("failed"):
            raise studio_base.Conflict(agent["name"] + " is " + ("asleep" if agent.get("stopped") else "failed")
                                      + "; start it again first")
        if not agent.get("session"):
            raise studio_base.Conflict(agent["name"] + " has no session yet")
        adapter = self.adapters.get(agent["provider"]) if self.adapters else None
        if adapter is None or not hasattr(adapter, "interactive_argv"):
            raise studio_base.ToolError("no interactive terminal for " + str(agent["provider"]))
        lock = self.studio._agent_lock(agent["id"])
        if not lock.acquire(timeout=2.0):
            raise studio_base.Conflict(agent["name"] + " is in the middle of a turn; try again when it finishes")
        try:
            agent = self.studio.agent(agent["id"])
            session = agent["session"]
            if (agent.get("policy") or 0) < launch.POLICY:
                raise studio_base.Conflict(agent["name"] + "'s permissions predate a security update; start it again")
            if getattr(adapter, "needs_live_process", False) and not adapter.alive(session):
                session = adapter.deliver(session, "Robin opened your terminal in TAKAMA.", cwd=agent["cwd"],
                                          flags=agent.get("flags") or [])
                changes = {"busy": True}
                if session != agent["session"]:
                    changes.update(session=session, generation=agent.get("generation", 0) + 1)
                self.studio.update(agent["id"], **changes)
            argv = adapter.interactive_argv(session, cwd=agent["cwd"], flags=agent.get("flags") or [])
            env = adapter.call_env() if hasattr(adapter, "call_env") else {}
            live, _ = self.terms.open(agent["id"], argv, agent["cwd"], env=env, generation=agent.get("generation", 0))
            watcher = self.studio.deliverer.attach
            if hasattr(watcher, "opened_terminal"):
                watcher.opened_terminal(agent["provider"], session, live.proc.pid)
            self._attached_at = float("-inf")
        finally:
            lock.release()
        self.studio.note(agent["name"] + ": terminal opened in TAKAMA", agent=agent["id"], world=agent.get("world"))
        return live

    def robin_term_action(self, agent_id, name, body):
        """Input, resize, takeover or detach. A terminal that is only a view closes when nobody looks at it, because
        messages wait while it is open."""
        viewer = body.get("viewer")
        live = self.terms.get(agent_id)
        if live is None:
            raise studio_base.Conflict("this terminal has ended; open it again")
        if name == "input":
            try:
                data = base64.b64decode(body.get("data") or "", validate=True)
            except ValueError:
                raise studio_base.ToolError("data must be base64")
            return {"seq": live.write(viewer, int(body.get("seq")), data)}
        if name == "resize":
            live.resize(int(body.get("cols")), int(body.get("rows")))
            return {"cols": live.size[0], "rows": live.size[1]}
        if name == "takeover":
            if not isinstance(viewer, str) or not VIEWER_RE.match(viewer):
                raise studio_base.ToolError("viewer must be 4-64 letters, digits, _ or -")
            live.take_lease(viewer)
            live.redraw()
            return {"lease": viewer}
        live.release(viewer)
        agent = self.studio.agent(agent_id)
        adapter = self.adapters.get(agent["provider"]) if self.adapters else None
        if live.lease is None and (agent["provider"] == "claude" or getattr(adapter, "terminal_is_view", False)):
            self.terms.stop(agent_id)
            self._attached_at = float("-inf")
        return {"detached": True, "running": True}

    # -- stopping and restarting -------------------------------------------------------------------

    def robin_stop_agent(self, body):
        """Stop one agent: its terminal, then the provider's own session or turn. Only then does it show as stopped."""
        with self.studio.lifecycle(body.get("agent") or ""):
            return self._robin_stop(self.studio.agent(body.get("agent")))

    def _robin_stop(self, agent, *, by="Robin", rest="robin", reason=None):
        """Stop one agent. One that is still starting has nothing to stop yet: its new ``gen`` cancels a queued wake, or
        ends the session as soon as its start returns."""
        starting = ((agent.get("stopped") and agent["id"] in self._waking)
                    or not (agent.get("session") or agent.get("stopped") or agent.get("failed")))
        if starting:
            self.studio.update(agent["id"], rest=rest, gen=agent.get("gen", 0) + 1, wake_owed=None)
            self.studio.note(by + " stopped " + agent["name"] + " while it was starting; its session stops as soon as "
                             "its start returns", agent=agent["id"], world=agent.get("world"))
            return {"stopped": agent["id"], "starting": True}
        problems = self._stop_agent(agent)
        if problems:
            raise studio_base.Conflict(agent["name"] + " did not stop: " + "; ".join(problems))
        self.studio.update(agent["id"], rest=rest, handoff_ask=None, wake_owed=None)
        self.studio.note(by + " stopped " + agent["name"] + (" (" + reason + ")" if reason else ""),
                         agent=agent["id"], world=agent.get("world"))
        return {"stopped": agent["id"]}

    def stop_worker(self, agent, *, by, who, reason=None):
        """Stop one worker for its PM or for the owner. It wakes again only for the owner's own message (stopped by the
        owner) or after ``restart_agent`` (stopped by its PM)."""
        with self.studio.lifecycle(agent["id"]):
            return self._robin_stop(self.studio.agent(agent["id"]), by=who, rest="robin" if by == "robin" else "pm",
                                  reason=reason)

    def robin_start_again(self, body):
        """Start a project's failed lead again: a fresh session from its handoff, with its access, its workers and the
        messages that wait for it."""
        agent = self.studio.agent(body.get("agent"))
        if agent["role"] != "pm" or resident_home.is_resident(agent):
            raise studio_base.ToolError(agent["name"] + " does not lead a project")
        if not agent.get("failed"):
            raise studio_base.Conflict(agent["name"] + " is not stopped by an error")
        return self.restart_agent(agent, by_robin=True, who="Robin")

    def restart_agent(self, agent, *, by_robin, who):
        """A fresh session with the same access, cleared of what held or failed it. A worker, and a lead that never started,
        get their first task again. It counts as an automatic start under the charter's limits unless the owner asks.
        One that cannot start keeps its failure, so it still asks for help and can be started again."""
        agent_id = agent["id"]
        with self.studio.lifecycle(agent_id):
            current = self.studio.agent(agent_id)
            if not current.get("stopped"):
                problems = self._stop_agent(current)
                if problems:
                    raise studio_base.Conflict(current["name"] + " did not stop: " + "; ".join(problems))
            starts = [r for r in self.studio.store.tables.get("launches", {}).values()
                      if r.get("agent") == agent_id and (agent["role"] == "worker" or not agent.get("session"))]
            task = min(starts, key=lambda r: r.get("created_at") or "")["request"].get("task") if starts else None
            self.studio.update(agent_id, failed=None, held_uncertain=False, paused=None, paused_chains=None,
                               rest="restart", handoff_ask=None, restart_task=(task or "")[:2000] or None)
        woke, why = self.wake_seat(agent_id, by_robin=by_robin)
        if not woke:
            if current.get("failed"):
                self.studio.update(agent_id, failed=current["failed"])
            later = ". Try again when one has finished" if "already running" in str(why) else ""
            raise studio_base.Conflict(current["name"] + " could not restart: " + str(why) + later)
        self.studio.note(who + " restarted " + current["name"] + ": a fresh session with its task and access",
                         agent=agent_id, world=current.get("world"))
        return {"restarted": agent_id}

    def _stop_agent(self, agent):
        """Stop its terminal and session, then mark it stopped. Returns problems. The new ``gen`` cancels a queued wake."""
        problems = []
        if not self.terms.stop(agent["id"]):
            problems.append("its terminal process tree is still running")
        adapter = self.adapters.get(agent["provider"]) if self.adapters else None
        if adapter is not None and agent.get("session"):
            try:
                adapter.stop(agent["session"])
            except Exception as exc:
                problems.append(str(exc)[:160])
        if not problems:
            self.studio.update(agent["id"], stopped=True, busy=False, rest="closed",
                               gen=self.studio.agent(agent["id"]).get("gen", 0) + 1)
        return problems

    def stop_all_sessions(self):
        """Stop every agent and return (names, [{name, error}]). Those in their first turn have no session yet: they are
        marked first, then every headless turn still running is ended."""
        stopped, failed = [], []
        for agent in list(self.studio.agents().values()):
            if agent.get("session") or agent.get("stopped") or agent.get("failed"):
                continue
            with self.studio.lifecycle(agent["id"]):
                self.studio.update(agent["id"], gen=agent.get("gen", 0) + 1, stopped=True, rest="robin")
            stopped.append(agent["name"] + " (while starting)")
        for name, adapter in (self.adapters or {}).items():
            for key, proc in list((getattr(adapter, "_live", None) or {}).items()):
                if not adapter._kill_tree(proc):
                    failed.append({"name": name + " turn " + str(key)[:40], "error": "its process did not stop"})
        for agent in list(self.studio.agents().values()):
            if not agent.get("session") or agent.get("stopped"):
                continue
            problems = self._stop_agent(agent)
            if problems:
                failed.append({"name": agent["name"], "error": "; ".join(problems)[:200]})
                self.studio.note(agent["name"] + ": stop failed: " + "; ".join(problems)[:80], agent=agent["id"],
                                 world=agent.get("world"))
                continue
            stopped.append(agent["name"])
        return stopped, failed

    def stop_leftovers(self):
        """Stop the idle sessions an earlier run left awake in this studio's agents' folders. Their conversations stay,
        and the next message wakes them. One that works, or that the owner has open, goes on. Returns the names."""
        folders = {os.path.realpath(a["cwd"]): a for a in self.studio.agents().values() if a.get("cwd")}
        stopped = []
        for name, adapter in (self.adapters or {}).items():
            look = getattr(adapter, "idle_sessions", None)
            if look is None:
                continue
            try:
                idle = [(s, folders.get(os.path.realpath(cwd))) for s, cwd in look() if cwd]
            except Exception:
                continue
            for session, agent in idle:
                if agent is None or agent.get("provider") != name or self.studio.deliverer.attach.attached(name, session):
                    continue
                try:
                    adapter.stop(session)
                except Exception:
                    continue
                stopped.append(agent["name"])
                self.studio.note(agent["name"] + ": its idle session from before TAKAMA started was stopped",
                                 agent=agent["id"], world=agent.get("world"))
        return stopped

    def close_terminals_leaving_agents(self):
        """Close every terminal without stopping agents. Returns the names of those whose live turn this cuts: all but
        Claude's run inside their terminal."""
        cut = []
        for agent_id in list(self.terms.live()):
            agent = self.studio.agent(agent_id)
            if agent["provider"] != "claude" and agent.get("busy"):
                cut.append(agent["name"])
            self.terms.stop(agent_id)
        return cut

    # -- models, and starting Main -----------------------------------------------------------------

    def _validated_model(self, provider, model):
        if model is None:
            return None
        if not isinstance(model, str):
            raise studio_base.ToolError("model must be a string")
        if not provider_registry.valid_model(model):
            raise studio_base.ToolError(provider_registry.MODEL_RULE)
        if provider == hermes_box.NAME:
            try:
                hermes_service.service().model(model)
            except hermes_service.NotSet as exc:
                raise studio_base.ToolError(str(exc))
        return model

    def _validated_effort(self, provider, model, effort):
        """An effort level the chosen model takes, or None for the brand's own default."""
        if effort is None:
            return None
        if effort not in [level["id"] for level in provider_registry.efforts(provider, model, self.brand_models)]:
            raise studio_base.ToolError("this model does not offer that effort level")
        return effort

    def _ensure_desk_world(self):
        if owner_api.DESK_WORLD in self.studio.store.tables.get("worlds", {}):
            return
        folder = Path(self.vault) / studio_base.DESK_FOLDER
        folder.mkdir(parents=True, exist_ok=True)
        self.studio.add_world(owner_api.DESK_WORLD, folder, name="Desk")

    def _ensure_desk_thread(self, agent_id):
        desk_thread = self.studio.desk_thread()
        if desk_thread is None:
            folder = self.studio.store.tables["worlds"][owner_api.DESK_WORLD]["folder"]
            record = self.studio.book.open(owner_api.DESK_WORLD, folder, "Main", [agent_id, studio_base.ROBIN])
            self.studio.set_desk(record["id"])
        else:
            self.studio.book.join(desk_thread, agent_id)

    def _seed_standing(self):
        """Write a short starter of Main's standing instructions, only when the file is missing."""
        if self.vault is None:
            return
        path = Path(self.vault) / studio_base.STANDING
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
        except OSError:
            return
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(STANDING_STARTER.format(date=datetime.now().strftime("%Y-%m-%d")))

    def _launch_main(self, agent_id, provider, adapter, model, *, effort=None, generation=None):
        self._seed_standing()
        try:
            launch.launch(self.studio, self.tokens, agent_id=agent_id, name="Main", role="main",
                          world=owner_api.DESK_WORLD, provider=provider, adapter=adapter, vault=self.vault,
                          state_root=self.state_root, host_url=self.url, task=MAIN_TASK.format(desk=self.studio.desk_thread()),
                          grant_paths=[MAIN_MEMORY] if self.vault is not None else None, model=model, effort=effort, task_author="Robin",
                          generation=generation)
        except Exception as exc:
            self.studio.store.commit({"host_errors": {agent_id: {"at": time.time(), "error": repr(exc)[:500]}}})
