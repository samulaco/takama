"""Host, seats: waking one, what follows its turn, a full context, and handing over to a fresh session."""
from __future__ import annotations

import hashlib
import posixpath
import threading
import time
from datetime import datetime, timezone

from agents import charter as charter_mod
from agents import context_fill
from core import kits
from studio import launch
from studio import ledger as ledger_mod
from server import owner_api
from agents import packets
from agents import provider_registry
from agents import resident_home
from core import studio_base
from server.host_base import _ago, HANDOFF_BOUNDARY, HANDOFF_COMPACT, HANDOFF_REQUEST


class Seats:
    """The part of ``Host`` that starts, wakes and rests agents."""

    # -- starting and waking -----------------------------------------------------------------------

    def _auto_launch(self, record, proposer):
        """Start a launch request without a card when the owner's charter allows it. Returns the rule's name, or None.
        One lock covers the rule, the limits and the start, so two requests at once cannot both pass a limit."""
        if not self.adapters:
            return None
        request = record["request"]
        if self.charter.launch_rule(self.studio, request, proposer) is not None:
            self.make_room()
        with self.lock:
            rule = self.charter.launch_rule(self.studio, request, proposer)
            if rule is None:
                return None
            why = self.charter.over_limit(self.studio, request["world"], waking=self._waking)
            if why:
                self.studio.note("A card instead of an automatic start for " + request["name"] + ": " + why,
                                 agent=proposer["id"], world=request["world"])
                return None
            approved, first = self.launches.begin_approval(record["id"], record["revision"], by="charter:" + rule)
            if first:
                self.charter.record_start()
        if first:
            self.studio.note(proposer["name"] + " started " + request["name"] + " (no card: "
                             + charter_mod.RULES[rule] + ")", agent=proposer["id"], world=request["world"])
            threading.Thread(target=self._run_launch, args=(approved,), kwargs={"by_robin": False},
                             name="takama-launch", daemon=True).start()
        return rule

    def wake_reader(self, agent_id, *, by_robin=False, robin_entry=None):
        """``wake_seat`` for a message that waits to be read: when it is the owner's and no place is free, the wake is owed."""
        return self.wake_seat(agent_id, by_robin=by_robin, robin_entry=robin_entry, owed=by_robin)

    def wake_seat(self, agent_id, *, by_robin=False, robin_entry=None, owed=False):
        """Wake a resting seat: a fresh session with its saved brand, model and access, from its handoff.
        Returns (woke, why). With ``owed``, one that only the limits keep resting is kept as ``wake_owed`` for
        ``wake_waiting``."""
        agent = self.studio.agent(agent_id)
        if not agent.get("stopped") or agent.get("failed"):
            return (not agent.get("failed")), ("it has failed and needs Robin" if agent.get("failed") else None)
        adapter = self.adapters.get(agent["provider"]) if self.adapters else None
        if adapter is None:
            return False, "no " + str(agent["provider"]) + " adapter is available"
        if agent.get("cooldown") and not by_robin:
            return False, agent["wake_owed"]["why"] if agent.get("wake_owed") else "its plan's limit has run out"
        self.make_room()
        with self.lock:
            if agent_id in self._waking:
                return True, None
            agent = self.studio.agent(agent_id)
            source = (self.studio.store.tables.get("thread_entries", {}).get(robin_entry) or {}) if by_robin else {}
            direct = (source.get("from") == studio_base.ROBIN and source.get("kind") in ("message", "answer")
                      and agent_id in source.get("to", []))
            bypass = self.charter.hourly_limit() if direct else None
            ok, why = self.charter.may_wake(self.studio, agent, by_robin=by_robin, waking=self._waking,
                                            owner_action=direct)
            if not ok:
                waits = owed and self.charter.closed_to(self.studio, agent, by_robin=by_robin) is None
                if waits and not agent.get("wake_owed"):
                    self.studio.update(agent_id, wake_owed={"entry": robin_entry, "why": why, "at": studio_base._now_iso()})
                if not (waits and agent.get("wake_owed")):
                    self.studio.note(agent["name"] + " stays resting: " + why + (". It starts when a place is free" if waits else ""),
                                     agent=agent_id, world=agent.get("world"))
                return False, why
            if agent.get("wake_owed"):
                self.studio.update(agent_id, wake_owed=None)
            self._waking[agent_id] = agent.get("world")
            self.charter.record_start()
            generation = agent.get("gen", 0)
        if bypass:
            source_id = source.get("reply_to") if source["kind"] == "answer" else None
            trigger = "card " + source_id if source_id else "message " + source["id"]
            self.studio.note("Hourly start limit bypassed for " + agent["name"] + " on Robin's " + trigger,
                             agent=agent_id, world=agent.get("world"))
        self.studio.note(agent["name"] + " is waking: a fresh session from its handoff", agent=agent_id,
                         world=agent.get("world"))
        threading.Thread(target=self._wake, args=(agent_id, generation), name="takama-wake", daemon=True).start()
        return True, None

    def wake_waiting(self):
        """Wake each resting seat the owner wrote to while no place was free, once one is, and each that met its plan's
        limit, once it lifts. Called by the loop."""
        for agent_id, agent in list(self.studio.agents().items()):
            owed = agent.get("wake_owed")
            if not owed or agent_id in self._waking or agent.get("cooldown"):
                continue
            if not agent.get("stopped") or agent.get("failed") or agent.get("retired"):
                self.studio.update(agent_id, wake_owed=None)
            else:
                self.wake_seat(agent_id, by_robin=True, robin_entry=owed.get("entry"), owed=True)

    def _wake(self, agent_id, generation):
        """Start the seat from its record as it is now. A stop or a brand change since the wake was asked for has changed
        its ``gen``, and wins."""
        try:
            with self.lock:
                agent = self.studio.agent(agent_id)
                if agent.get("gen", 0) != generation or not agent.get("stopped") or agent.get("failed"):
                    self.studio.note(agent["name"] + ": wake cancelled (Robin changed or stopped it)", agent=agent_id,
                                     world=agent.get("world"))
                    return
            adapter = self.adapters[agent["provider"]]
            if agent["role"] == "main":
                self._launch_main(agent["id"], agent["provider"], adapter, agent.get("model"), effort=agent.get("effort"), generation=generation)
            else:
                task = launch.WAKE_TASK.format(name=agent["name"], role=agent["role"], world=agent["world"])
                if agent.get("restart_task"):  # a restarted worker's own task
                    task += " Your task, as first given: " + agent["restart_task"]
                launch.launch(self.studio, self.tokens, agent_id=agent["id"], name=agent["name"], role=agent["role"],
                              world=agent["world"], provider=agent["provider"], adapter=adapter, vault=self.vault,
                              state_root=self.state_root, host_url=self.url, task=task, grant_paths=agent.get("grant"),
                              model=agent.get("model"), effort=agent.get("effort"), parent=agent.get("parent"), preset=agent.get("preset"),
                              generation=generation)
                self.collect_reply(agent["id"])
        except Exception as exc:
            self.studio.store.commit({"host_errors": {agent_id: {"at": time.time(), "error": repr(exc)[:500]}}})
        finally:
            with self.lock:
                self._waking.pop(agent_id, None)

    def robin_seat(self, body):
        """Move a resting seat to another brand, model or effort, or rest an idle one first. It keeps its role, access and
        handoff, so its next session goes on from there."""
        agent = self.studio.agent(body.get("agent"))
        resting = agent.get("stopped") and not agent.get("failed")
        if not resting and not (body.get("rest") is True and agent.get("session") and not agent.get("failed")):
            raise studio_base.Conflict(agent["name"] + " must be resting to change brand; stop it first")
        provider = body.get("provider", agent["provider"])
        self._unknown_provider(provider, hotaru=resident_home.is_resident(agent))
        if provider in ("gemini", "hermes") and agent["role"] != "worker":
            raise studio_base.ToolError(provider_registry.require(provider)["label"].split(" (")[0] +
                                       " can only be a worker: it cannot call TAKAMA's tools")
        if not self.adapters or provider not in self.adapters:
            raise studio_base.ToolError(str(provider) + " is not available on this Mac")
        model = self._validated_model(provider, body.get("model"))
        effort = self._validated_effort(provider, model, body.get("effort"))
        if not resting:
            with self.studio._agent_lock(agent["id"]):
                agent = self.studio.agent(agent["id"])
                if agent.get("busy"):
                    raise studio_base.Conflict(agent["name"] + " is working; change its model when it finishes, or stop it first")
                problems = [] if agent.get("stopped") else self._stop_agent(agent)
            if problems:
                raise studio_base.Conflict(agent["name"] + " did not stop: " + "; ".join(problems))
        with self.lock:
            if agent["id"] in self._waking:
                raise studio_base.Conflict(agent["name"] + " is waking right now; change its brand once it rests again")
            agent = self.studio.agent(agent["id"])
            record = self.studio.update(agent["id"], provider=provider, model=model, effort=effort, session=None, flags=None, cwd=None,
                                        context=None, handoff_ask=None, cooldown=None, gen=agent.get("gen", 0) + 1)
        self.studio.note("Robin moved " + agent["name"] + " to " + provider + (" " + model if model else "")
                         + (", effort " + effort if effort else "") + "; it continues from its handoff", agent=agent["id"], world=agent.get("world"))
        return {"agent": record["id"], "provider": provider, "model": model, "effort": effort}

    # -- what follows a turn -----------------------------------------------------------------------

    def after_seat_turn(self, agent_id):
        self.collect_reply(agent_id)
        self.collect_late_images(agent_id)
        self.check_context(agent_id)

    def collect_late_images(self, agent_id):
        """Keep the images a turn made after its last post (Codex writes its prompts late), and tell the seat and its PM
        their names. What Hotaru pictures goes to his own folder and is nobody's take."""
        agent = self.studio.agents().get(agent_id)
        if resident_home.is_resident(agent):
            self.studio.collect_images(agent)
            return None
        if not agent or agent.get("role") != "worker" or agent.get("provider") not in ("codex", "gemini"):
            return None
        copied = self.studio.collect_images(agent)
        images = [c for c in copied if not c.endswith(".md")]
        if not images:
            return None
        text = ("TAKAMA copied the images " + agent["name"] + "'s turn made into its folder, each with its prompt in "
                "the matching .md: " + ", ".join(images) + ". Use these names.")
        cause, hop = self.studio.last_chain(agent_id)
        try:
            entry = self.studio.host_note(agent, text, cause=cause, hop=hop)
        except studio_base.ToolError:
            entry = None
        self.studio.takes.record(world=agent.get("world"), maker=agent, files=copied, entry=entry and entry["id"],
                                 thread=entry["thread"] if entry else self.studio.project_room(agent.get("world")),
                                 text="", cost=lambda: self.studio.take_cost(agent))
        return entry

    def collect_reply(self, agent_id):
        """Post the final reply of a brand that cannot call TAKAMA's tools as its report, on the chain of its turn.
        ``Studio._pump`` took those of delivered turns, under the same lock; a first turn's is taken here."""
        agent = self.studio.agents().get(agent_id)
        adapter = (self.adapters or {}).get(agent["provider"]) if agent else None
        take = getattr(adapter, "take_reply", None)
        if take is None:
            return None
        with self.studio._agent_lock(agent_id):
            waiting = self.studio.replies.pop(agent_id, [])
            if not waiting and agent.get("session"):
                text = take(agent["session"])
                if text is not None:
                    waiting = [{"text": text, "cause": None, "hop": 0}]
        posted = None
        for reply in waiting:
            text = reply["text"].strip() or "(" + agent["name"] + " ended its turn without a reply)"
            try:
                posted = self.studio.report(agent_id, text[:15000], cause=reply["cause"], hop=reply["hop"])
            except studio_base.ToolError as exc:
                self.studio.note(agent["name"] + "'s reply could not be posted: " + str(exc)[:120], agent=agent_id,
                                 world=agent.get("world"))
        return posted

    def rest_for_refresh(self, agent_id):
        """Rest an idle seat whose world's read limits changed, so its next session starts with the new ones."""
        with self.studio._agent_lock(agent_id):
            agent = self.studio.agents().get(agent_id)
            if not agent or not agent.get("refresh") or agent.get("busy") or agent.get("stopped") or agent.get("failed"):
                return False
            if self._stop_agent(agent):
                return False
        self.studio.update(agent_id, rest="refresh", refresh=None)
        self.studio.note(agent["name"] + " rested so its next session starts with the new limits around its world",
                         agent=agent_id, world=agent.get("world"))
        return True

    def refresh_marked(self):
        """Rest the idle seats marked by a world change; busy ones rest after their turn."""
        for agent_id, agent in list(self.studio.agents().items()):
            if agent.get("refresh"):
                self.rest_for_refresh(agent_id)

    # -- a full context ----------------------------------------------------------------------------

    def check_context(self, agent_id, *, measure=context_fill.fill, now=None):
        """After a turn, record how full the context is. Past ``HANDOFF_ASK`` the seat is asked once for its handoff.
        Past ``ROLLOVER`` it rests, once that file changed or ``HANDOFF_WAIT`` passed: no session starts from an old one."""
        agent = self.studio.agents().get(agent_id)
        if not agent or agent.get("stopped") or agent.get("failed"):
            return
        if agent.get("refresh") and self.rest_for_refresh(agent_id):
            return
        now = time.time() if now is None else now
        if (agent.get("handoff_ask") or {}).get("compact"):
            self.studio.update(agent_id, handoff_ask={**agent["handoff_ask"], "idle_since": now})
            self.finish_compact(agent_id, now)
            return
        # Hotaru's memory has no set length or shape
        his_own = resident_home.is_resident(agent)
        oversize = not his_own and packets.handoff_too_long(self.vault, agent.get("handoff"))
        if oversize != bool(agent.get("handoff_oversize")):
            agent = self.studio.update(agent_id, handoff_oversize=oversize)
            if oversize:
                try:
                    self.ask_for_handoff(agent_id, now=now, rewrite=True)
                except (studio_base.ToolError, studio_base.Conflict):
                    self.studio.update(agent_id, handoff_oversize=False)
                agent = self.studio.agent(agent_id)
        # the handoff's fixed shape, asked about once
        unshaped = None if his_own else packets.handoff_shape_problem(self.vault, agent.get("handoff"))
        if bool(unshaped) != bool(agent.get("handoff_unshaped")):
            agent = self.studio.update(agent_id, handoff_unshaped=unshaped or None)
            if unshaped and not oversize and not agent.get("handoff_ask"):
                try:
                    self.ask_for_handoff(agent_id, now=now, rewrite=True, why=unshaped)
                except (studio_base.ToolError, studio_base.Conflict):
                    self.studio.update(agent_id, handoff_unshaped=None)
                agent = self.studio.agent(agent_id)
        # how full it is, and what follows
        measured = measure(agent)
        if not measured:
            if agent.get("context") and not agent["context"].get("stale"):
                self.studio.update(agent_id, context={**agent["context"], "stale": True})  # this turn was not measured
            return
        tokens, window = measured
        reported = self.usage.context_window(agent, now)
        window = reported or window
        context = {"tokens": tokens, "window": window, "measured_at": now}
        if reported:
            context["window_reported"] = True
        agent = self.studio.update(agent_id, context=context)
        if tokens < context_fill.HANDOFF_ASK * window:
            if agent.get("handoff_ask") and not agent["handoff_ask"].get("boundary"):
                self.studio.update(agent_id, handoff_ask=None)
            return
        ask = agent.get("handoff_ask")
        if ask is None and owner_api.handoff_file(self.vault, agent.get("handoff")) is not None:
            try:
                self.ask_for_handoff(agent_id, now=now)
            except studio_base.ToolError:
                self.studio.update(agent_id, handoff_ask={"at": now, "by": "host", "sent": False})
            return
        if tokens < context_fill.ROLLOVER * window:
            return
        if ask is not None:
            self.studio.update(agent_id, handoff_ask={**ask, "idle_since": now})
            self._rest_if_handoff_ready(agent_id, now)
            return
        self._rest_rollover(agent_id, tokens, window)

    def at_task_boundary(self, agent_id, *, measure=context_fill.fill):
        """After a ledger item is done past ``ledger.BOUNDARY`` of the context, ask for the handoff, so the next session
        starts between tasks. Measured now: the stored reading is from the last turn's end."""
        agent = self.studio.agents().get(agent_id)
        if not agent or agent.get("handoff_ask") or agent.get("stopped") or agent.get("failed"):
            return False
        try:
            measured = measure(agent)
        except Exception:
            measured = None
        if measured:
            ctx = {"tokens": measured[0], "window": self.usage.context_window(agent) or measured[1]}
        else:
            ctx = agent.get("context")
        if not ctx:
            return False
        if ctx["tokens"] < ledger_mod.BOUNDARY * ctx["window"]:
            return False
        if owner_api.handoff_file(self.vault, agent.get("handoff")) is None:
            return False
        try:
            self.ask_for_handoff(agent_id, boundary=True)
        except (studio_base.ToolError, studio_base.Conflict):
            return False
        return True

    # -- asking for the handoff, then resting ------------------------------------------------------

    def archive_handoff(self, agent, reason):
        """Append the handoff as it is to ``handoff-archive.md`` beside it, once per version. Returns that path, or None."""
        rel = agent.get("handoff")
        if not rel or self.vault is None:
            return None
        data = kits.read_regular(self.vault, rel, 4 * 1024 * 1024)
        if not data or not data.strip():
            return None
        digest = hashlib.sha256(data).hexdigest()
        if self.studio.store.tables.get("handoff_archived", {}).get(agent["id"]) == digest:
            return None
        archive = posixpath.join(posixpath.dirname(rel), "handoff-archive.md")
        header = ("\n\n---\n\n## " + datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC") + " · "
                  + agent["name"] + " · before " + reason + "\n\n")
        try:
            ledger_mod.append_file(self.vault, archive, header.encode("utf-8") + data)
        except OSError as exc:
            self.studio.note("TAKAMA could not archive " + agent["name"] + "'s handoff: " + type(exc).__name__,
                             agent=agent["id"], world=agent.get("world"))
            return None
        self.studio.store.commit({"handoff_archived": {agent["id"]: digest}})
        return archive

    def ask_for_handoff(self, agent_id, *, by_robin=False, now=None, rewrite=False, boundary=False, compact=False, why=None):
        """Ask a running seat for its handoff in its home conversation (a worker: with its PM) and remember when, in
        ``handoff_ask``. The handoff as it is goes to its archive first. After ``compact`` the seat rests however full it is,
        and only once the handoff is written."""
        agent = self.studio.agent(agent_id)
        if agent.get("stopped") or agent.get("failed"):
            raise studio_base.Conflict(agent["name"] + " is asleep; it starts from its handoff when it wakes")
        if owner_api.handoff_file(self.vault, agent.get("handoff")) is None:
            raise studio_base.ToolError(agent["name"] + " keeps no handoff file")
        if compact and (agent.get("handoff_ask") or {}).get("compact"):
            raise studio_base.Conflict(agent["name"] + " is already being compacted")
        if compact and self.studio.in_turn(agent):
            raise studio_base.Conflict(agent["name"] + " is working. Compact its conversation when it finishes")
        if compact and agent.get("paused"):
            raise studio_base.Conflict(agent["name"] + " is paused. Let it continue first")
        started = time.time() if now is None else now
        thread = (None if agent["role"] == "worker" and agent.get("parent")
                  else self.studio.direct_room(agent_id) if compact and resident_home.is_resident(agent)
                  else self.studio.home_thread(agent))
        ask = {"at": started, "by": "robin" if by_robin else "host", "sent": True, **({"boundary": True} if boundary else {}),
               **({"compact": True, "thread": thread} if compact else {})}
        self.studio.update(agent_id, handoff_ask=ask)
        self.archive_handoff(agent, "a rewrite" if rewrite else "a task boundary" if boundary else "a compact" if compact else "an update")
        request = (packets.HANDOFF_REWRITE if rewrite else HANDOFF_BOUNDARY if boundary else HANDOFF_COMPACT if compact
                   else HANDOFF_REQUEST)
        if resident_home.is_resident(agent):
            request = resident_home.KEEP.format(handoff=agent["handoff"])
        try:
            if agent["role"] == "worker" and agent.get("parent"):
                self.studio.host_note(agent, request)
            else:
                if thread is None:
                    raise studio_base.ToolError(agent["name"] + " has no conversation to ask in")
                self.studio.book.join(thread, agent_id)
                self.studio.host_line(thread, request, [agent_id])
        except studio_base.ToolError:
            self.studio.update(agent_id, handoff_ask=None if compact else {**ask, "sent": False})
            raise
        self.studio.note(("Robin asked " if by_robin else "TAKAMA asked ") + agent["name"]
                         + " to update its handoff" + ((" (" + why + ")" if why else " (over 8,000 characters)")
                                                      if rewrite else "" if by_robin
                                                      else " (it finished a ledger item)" if boundary
                                                      else " (its context is getting full)"),
                         agent=agent_id, world=agent.get("world"))
        return {"asked": agent_id, "at": started}

    def check_handoff_waits(self, now=None):
        """Rest the idle seats whose handoff request was answered or has waited long enough. Called by the loop."""
        now = time.time() if now is None else now
        for agent_id, agent in list(self.studio.agents().items()):
            if (agent.get("handoff_ask") or {}).get("compact"):
                self.finish_compact(agent_id, now)
            elif agent.get("handoff_ask") and agent.get("context"):
                self._rest_if_handoff_ready(agent_id, now)

    def finish_compact(self, agent_id, now=None):
        """Rest a seat the owner compacts once it wrote its handoff. One that wrote none within ``HANDOFF_WAIT`` of its last
        turn keeps its conversation as it is."""
        now = time.time() if now is None else now
        agent = self.studio.agent(agent_id)
        ask = agent.get("handoff_ask") or {}
        if not ask.get("compact") or self.studio.in_turn(agent):
            return False
        if agent.get("stopped") or agent.get("failed"):
            self.studio.update(agent_id, handoff_ask=None)
            return False
        written = self._handoff_written(agent)
        if written is not None and written > ask["at"]:
            lock = self.studio._agent_lock(agent_id)
            if not lock.acquire(blocking=False):
                return False  # a message is on its way to it; the loop tries again
            try:
                agent = self.studio.agent(agent_id)
                if self.studio.in_turn(agent) or agent.get("stopped") or agent.get("failed") or self._stop_agent(agent):
                    return False
            finally:
                lock.release()
            self.studio.update(agent_id, rest="rollover", handoff_ask=None)
            self._say_compacted(agent, ask, " was compacted. It wrote down what matters and goes on from there with the next "
                                            "message. Everything above stays here to read.")
            self._wake_for_mail(agent_id)
            return True
        if now - max(ask["at"], ask.get("idle_since") or 0) >= context_fill.HANDOFF_WAIT:
            self.studio.update(agent_id, handoff_ask=None)
            self._say_compacted(agent, ask, " was not compacted: it did not write its handoff. Its conversation goes on as it was.")
        return False

    def _say_compacted(self, agent, ask, words):
        """How a compact ended, in the activity and as a line in the conversation that wakes nobody."""
        self.studio.note(agent["name"] + words.split(". ")[0].rstrip("."), agent=agent["id"], world=agent.get("world"))
        if ask.get("thread"):
            self.studio.host_line(ask["thread"], agent["name"] + words, [])

    def _handoff_written(self, agent):
        """When a seat last wrote its handoff file, in seconds, or None."""
        full = owner_api.handoff_file(self.vault, agent.get("handoff"))
        try:
            return full.stat().st_mtime if full is not None else None
        except OSError:
            return None

    def _rest_if_handoff_ready(self, agent_id, now):
        agent = self.studio.agents().get(agent_id)
        ask, ctx = (agent or {}).get("handoff_ask"), (agent or {}).get("context")
        if not agent or not ask or not ctx or agent.get("busy") or agent.get("stopped") or agent.get("failed"):
            return False
        if ctx["tokens"] < (ledger_mod.BOUNDARY if ask.get("boundary") else context_fill.ROLLOVER) * ctx["window"]:
            return False
        written = self._handoff_written(agent)
        if written is not None and written > ask["at"]:
            return self._rest_rollover(agent_id, ctx["tokens"], ctx["window"])
        if now - max(ask["at"], ask.get("idle_since") or 0) >= context_fill.HANDOFF_WAIT:
            return self._rest_rollover(agent_id, ctx["tokens"], ctx["window"], lag=True, written=written, now=now)
        return False

    def _rest_rollover(self, agent_id, tokens, window, *, lag=False, written=None, now=None):
        """Rest a seat under its delivery lock, so no new turn starts between the check and the stop."""
        with self.studio._agent_lock(agent_id):
            agent = self.studio.agent(agent_id)
            if agent.get("busy") or agent.get("stopped") or agent.get("failed"):
                return False
            if self._stop_agent(agent):
                return False
        self.studio.update(agent_id, rest="rollover", handoff_ask=None)
        if lag:
            when = ("last written " + _ago(now - written) + " ago") if written else "never written"
            self.studio.note(agent["name"] + " was rested with a handoff " + when
                             + "; it may be missing recent work.", agent=agent_id, world=agent.get("world"))
        else:
            self.studio.note(agent["name"] + " rested at " + str(round(100 * tokens / window)) + "% of its context; its next "
                             "message starts a fresh session from its handoff", agent=agent_id, world=agent.get("world"))
        self._wake_for_mail(agent_id)
        return True

    def _wake_for_mail(self, agent_id):
        """Wake it now when mail arrived while it was being rested."""
        waiting = self.studio.mail.take(agent_id) if getattr(self.studio, "mail", None) is not None else []
        if waiting:
            self.studio.mail.hold(waiting, delay=0)
            self.wake_seat(agent_id)
