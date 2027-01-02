"""The TAKAMA Aki host: the local API that agents and the page call, the message bus and the loop behind them.

Loopback only. Every request carries a token: an agent's own for tools and signals, the owner's for ``/api/owner``.
Identity comes from the token, never from the request body. The viewer has its own port and short-lived keys, and
takes neither token. State lives outside the vault (``default_state_root``).
"""
from __future__ import annotations

import os
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import takama_mcp
import takama_signal
import usage as usage_mod
from core import bus
from core import channels as channels_mod
from core import mailroom
from core import studio_base
from core import threads
from core import vault_home
from core.coordination_store import CoordinationStore
from core.turns import TurnReceipts
from agents import attach
from agents import charter as charter_mod
from agents import delivery
from agents import hermes_box
from agents import provider_registry
from agents import providers
from agents import resident_home
from agents import term as term_mod
from agents import terminal
from agents import workers as workers_mod
from work import capture
from work import pages as pages_mod
from work import references as references_mod
from work import viewer as viewer_mod
from work import worlds as worlds_mod
from studio import launch
from studio import launches as launches_mod
from studio import ledger as ledger_mod
from studio import lookups
from studio import open_questions as questions_mod
from studio import signals as signals_mod
from studio import studio as studio_mod
from tables import explorer as explorer_mod
from tables import page_pictures
from tables import spatial
from resident import playground
from resident import playground_cli
from resident import resident
from server import owner_notes
from server.host_base import (
    _in_background, ATTACH_REFRESH, BUSY_RECONCILE, CSP, default_state_root, from_environment, LIVE_REFRESH,
    MAIN_MEMORY, MAIN_TASK, MAIN_TOOLS, MAX_BODY, NATS_PORT, OWNER_STUDIO_ACTIONS, page_csp, PORT, Tokens, TOOLS,
    TURN_LOST_AFTER, VIEWER_PORT)  # noqa: F401
from server.host_brands import Brands
from server.host_rest import Rests
from server.host_seats import Seats
from server.host_projects import Projects
from server.host_owner import OwnerRequests
from server.host_sessions import Sessions
from server.host_http import Http


class Host(Brands, Seats, Rests, Projects, OwnerRequests, Sessions, Http):
    def __init__(self, studio, tokens, *, owner_token=None, workers=8, open_terminal=None,
                adapters=None, vault=None, state_root=None, url=None):
        # The request, the loop and what they remember
        self.studio, self.tokens = studio, tokens
        self.owner_token = owner_token or "owner_" + secrets.token_urlsafe(32)
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="takama-pump")
        self.running = {}  # agent id -> its pump's future
        self.started_at = time.time()
        self.stop_event = threading.Event()
        self.quit_event = threading.Event()  # set by Close TAKAMA on the page
        self.lock = threading.Lock()
        self._open_terminal = open_terminal  # None: terminal.open_in_terminal
        self._attached_cache = frozenset()
        self._attached_at = float("-inf")
        self._reconciled_at = time.monotonic()
        self._live_sessions = {}  # brand -> its sessions with a live process
        self._live_at = None
        self._transcript_seen = {}  # agent id -> (log, its last change)
        self.adapters = adapters if adapters is not None else {}
        self.vault = Path(vault) if vault is not None else None
        self.state_root = Path(state_root) if state_root is not None else None
        self.url = url
        self._main_lock = threading.Lock()
        # Terminals, notices and launches
        self.terms = term_mod.Terminals()
        self.notices = channels_mod.Notices()
        studio.deliverer.channels = self.notices
        self.launches = launches_mod.LaunchBook(studio, self.vault)
        self.charter = charter_mod.Charter()
        self.roster_status = {}  # brand -> the startup check's answer
        self.launches.auto = self._auto_launch
        studio.waker = self.wake_reader
        studio.after_turn = self.after_seat_turn
        studio.on_decided = self._decided
        self._waking = {}  # seat id -> world; counted toward the caps
        # The parts, and what the studio tells them
        self.viewer = viewer_mod.Viewer(self.vault) if self.vault is not None else None
        self.pages = pages_mod.Pages(studio, self.viewer)
        self.refs = references_mod.ReferenceDesk(studio, self.vault) if self.vault is not None else None
        self.workers = workers_mod.Supervisor(self)
        studio.on_report = self._reported
        self.page_pictures = page_pictures.PagePictures(studio, self.viewer)
        self.questions = questions_mod.Questions(self)
        studio.on_post = self.questions.heard
        self.keeper = ledger_mod.Keeper(self)
        self.usage = usage_mod.Usage(self)
        studio.usage_reset = self.usage.reset_hint
        self._signin_open = {}  # brand -> when it was last opened
        self.brand_models = {}  # brand -> the models its own command lists
        self._models_at = {}  # brand -> when it was last asked, by time.monotonic()
        self._models_lock = threading.Lock()
        self._signin_lock = threading.Lock()
        studio.signed_in = self.brand_signed_in
        self.signals = signals_mod.Signals(self)
        self.playground = playground.Playground(self)
        self.resident = resident.Resident(self)
        self.lookups = lookups.Lookups(self)
        self.explorer = explorer_mod.Explorer(self)
        self.reveal_opener = None  # a test's fake, else /usr/bin/open
        self.copy_runner = _in_background  # a test runs it in place
        # First turns the last host left unfinished
        for agent in list(studio.agents().values()):
            if agent.get("first_turn") and not agent.get("session"):
                studio.update(agent["id"], first_turn=None)
        # What one-process turns print while they run
        for adapter in self.adapters.values():
            if hasattr(adapter, "on_step"):
                adapter.on_step = self._headless_step
            if hasattr(adapter, "on_files"):
                adapter.on_files = self._headless_files
                adapter.last_step = self._last_step

    def _reported(self, agent, text, files, entry):
        self.workers.on_report(agent, text, files)
        self.page_pictures.heard(agent, entry)

    def _headless_step(self, cwd, words):
        """A turn printed a step. Its seat works in a folder named by the seat's id."""
        agent_id = Path(str(cwd)).name
        if agent_id in self.studio.agents():
            self.studio.step(agent_id, words)
            self.spent(agent_id)

    def _last_step(self, cwd):
        """When this seat's hooks last reported a step (Unix), since some brands print nothing."""
        at = (self.studio.doing.get(Path(str(cwd)).name) or {}).get("at")
        return datetime.fromisoformat(at).timestamp() if at else None

    def spent(self, agent_id):
        """End Hotaru's turn once his energy is used up. Returns why, for a brand whose own hook ends the turn."""
        agent = self.studio.agents().get(agent_id)
        why = self.resident.spent() if resident_home.is_resident(agent) else None
        if not why:
            return None
        adapter = self.adapters.get(agent["provider"])
        if getattr(adapter, "synchronous", False):
            session = agent.get("session") or "start:" + str(agent.get("cwd"))
            threading.Thread(target=adapter.end, args=(session, why), name="takama-spent", daemon=True).start()
            return None
        self.studio.update(agent_id, cut=why)
        self.studio.turn_ended(agent_id)
        return why

    def _headless_files(self, cwd, paths):
        if resident_home.is_resident(self.studio.agents().get(Path(str(cwd)).name)):
            self.resident.self.saw(paths)

    # -- tool calls --------------------------------------------------------------------------------

    def call_tool(self, agent_id, name, args):
        """Run one tool for an agent. Hotaru has a few of his own; when he reads alone, the answer names no other file."""
        if name not in TOOLS:
            raise studio_base.ToolError("unknown tool")
        agent = self.studio.agents().get(agent_id)
        if resident_home.is_resident(agent):
            try:
                out = self._his_tool(agent_id, name, args)
            except studio_base.ToolError as exc:
                raise studio_base.ToolError(self.resident.only_his(agent, str(exc)))
            return self.resident.only_his(agent, out)
        if name in takama_mcp.RESIDENT_ONLY:
            raise studio_base.ToolError(name + " is Hotaru's")
        return self._tool(agent_id, name, args)

    def _his_tool(self, agent_id, name, args):
        """One of Hotaru's tools. What he looks at goes in his record."""
        why = self.resident.refuse(name, args)
        if why:
            raise studio_base.ToolError(why)
        if name == "research":
            return self.resident.research(args)
        if name == "wake_me":
            return self.resident.rest(args)
        if name == "taste":
            return self.resident.self.taste(args)
        if name == "about_me":
            return self.resident.self.about(args)
        if name == "thoughts":
            return self.resident.mind.tool(args)
        if name == "leave_note":
            return self.resident.notes.tool(args)
        out = self._tool(agent_id, name, args)
        if name in ("preview_media", "screenshot", "collect", "practice", "media_notes"):
            self.resident.self.saw([args.get("path"), *(args.get("paths") or [])])
        if name == "practice":
            self.resident.practised(args, out)
        return out

    def _tool(self, agent_id, name, args):
        s = self.studio
        if name in takama_mcp.SPATIAL_TOOLS:
            return spatial.tool(s, self.viewer, agent_id, name, args)
        if name in MAIN_TOOLS:
            if s.agent(agent_id)["role"] != "main":
                raise studio_base.ToolError(name + " is Main's")
            return self.main_tool(agent_id, name, args)
        if name in takama_mcp.SUPERVISION_TOOLS:
            return self.workers.tool(agent_id, name, args)
        if name == "research":
            return self.lookups.research(agent_id, args)
        if name == "ledger":
            kept = self.keeper.tool(agent_id, args)
            return s.reminded(agent_id, kept) if args.get("status") in ("done", "dropped") else kept
        if name == "propose_run":
            return self.keeper.propose_run(agent_id, args)
        if name == "peers":
            peers = s.peers(agent_id)
            if s.agent(agent_id)["role"] == "main":
                worlds = [{"world": w["id"], "name": w.get("name") or w["id"], "folder": w.get("folder"),
                           **({"inside": w["parent"]} if w.get("parent") else {})}
                          for w in s.store.tables.get("worlds", {}).values() if w["id"] != "desk" and not w.get("closed")]
                return {"agents": peers, "worlds": worlds}
            return peers
        if name == "post":
            sent = s.post(agent_id, args["thread"], args["text"], to=args.get("to"), reply_to=args.get("reply_to"),
                          needs_answer=args.get("needs_answer"))
            return s.reminded(agent_id, sent) if studio_base.ROBIN in (sent.get("to") or []) else sent
        if name == "read":
            return s.read(agent_id, args["thread"], since=args.get("since"), history=args.get("history") is True)
        if name == "ask":
            return s.ask(agent_id, args["peer"], args["question"], timeout=min(float(args.get("timeout", 300)), 900))
        if name == "report":
            sent = s.report(agent_id, args["text"], files=args.get("files"), revises=args.get("revises"),
                            needs=args.get("needs"), idea=args.get("idea"))
            return sent if args.get("needs") else s.reminded(agent_id, sent)
        if name == "take_back":
            return s.take_back(agent_id, args.get("request"), args.get("why"))
        if name == "assign":
            return s.assign(agent_id, args["worker"], args["brief"])
        if name == "roster":
            return self.roster(provider_registry.crew())
        if name == "answer_note":
            return owner_notes.tool(s, agent_id, args)
        if name == "wake_me":
            return s.wake_me(agent_id, args.get("minutes"), args.get("note"))
        if name in ("propose_agent", "propose_project"):
            self._require_ready(args.get("provider"))
        if name == "propose_agent":
            return self.launches.propose(agent_id, args)
        if name == "open_room":
            return s.open_room_tool(agent_id, args["title"], args["members"])
        if name == "remember":
            return s.remember(agent_id, args["rule"])
        if name == "propose_project":
            return self.propose_project(agent_id, args)
        return s.request_decision(agent_id, args["question"], args["options"], picks=args.get("picks"))

    # -- who is open or running --------------------------------------------------------------------

    def cached_attached(self):
        if time.monotonic() - self._attached_at > ATTACH_REFRESH:
            self._refresh_attached()
        return self._attached_cache

    def _refresh_attached(self):
        getter = getattr(self.studio.deliverer.attach, "attached_set", None)
        if getter is not None:
            try:
                self._attached_cache = getter()
            except Exception:
                pass
        self._attached_at = time.monotonic()

    def refresh_live(self):
        """Look up which sessions have a live process, for brands that keep one between turns (Claude).
        A brand that does not answer stays unknown."""
        agents = [a for a in list(self.studio.agents().values())
                  if a.get("session") and not (a.get("stopped") or a.get("failed") or a.get("retired"))]
        found = {}
        for name in {a.get("provider") for a in agents}:
            look = getattr(self.adapters.get(name), "live_sessions", None)
            if look is not None:
                try:
                    found[name] = frozenset(look())
                except Exception:
                    pass
        self._live_sessions = found
        self._live_at = time.monotonic()

    def is_asleep(self, agent):
        """Whether an idle seat has no process at all, so a message has to wake it. False while that is unknown."""
        adapter = self.adapters.get(agent.get("provider"))
        if hasattr(adapter, "live_sessions"):
            live = self._live_sessions.get(agent.get("provider"))
            return live is not None and agent.get("session") not in live
        return getattr(adapter, "needs_live_process", None) is False

    # -- the loop ----------------------------------------------------------------------------------

    def pump_all(self):
        """Start a pump for every agent that is not already being pumped."""
        for agent_id in list(self.studio.agents()):
            with self.lock:
                future = self.running.get(agent_id)
                if future is not None and not future.done():
                    continue
                self.running[agent_id] = self.pool.submit(self._pump_one, agent_id)

    def _pump_one(self, agent_id):
        try:
            return self.studio.pump(agent_id)
        except Exception as exc:
            self.studio.store.commit({"host_errors": {agent_id: {"at": time.time(), "error": repr(exc)[:500]}}})
            return None

    def watch_codex_attached(self, codex):
        """Close queued turns that an attached Codex terminal has finished."""
        for agent in list(self.studio.agents().values()):
            if agent["provider"] != "codex" or not agent["session"]:
                continue
            for turn in self.studio.deliverer.receipts.open_turns(agent["id"]):
                if str(turn.get("provider_turn", "")).startswith("queue:"):
                    since = datetime.fromtimestamp(turn["reserved_at"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
                    if codex.completed_since(agent["session"], since):
                        self.studio.turn_ended(agent["id"])

    def brands_in_use(self):
        """The brands of everyone here, and the one Hotaru thinks or would think with."""
        used = {a["provider"] for a in self.studio.agents().values() if not a.get("stopped") and not a.get("failed")}
        if self.resident.record()["on"]:
            used.add(self.resident.seat()["provider"])
        return sorted(p for p in used if p)

    def run_loop(self, codex=None, interval=0.5):
        while not self.stop_event.is_set():
            self.pump_all()
            if time.monotonic() - self._attached_at > ATTACH_REFRESH:
                self._refresh_attached()
            if self._live_at is None or time.monotonic() - self._live_at > LIVE_REFRESH:
                self.refresh_live()
            if codex is not None:
                try:
                    self.watch_codex_attached(codex)
                except OSError:
                    pass
            self._each(self.studio.fire_timers, self.workers.tick, self.questions.tick, self.keeper.tick, self.signals.tick,
                       self._ask_plans, self._tick_resident, self._tick_explore)
            if time.monotonic() - self._reconciled_at > BUSY_RECONCILE:
                self._reconciled_at = time.monotonic()
                self.reconcile_busy()
                self.check_provider_errors()
                self._each(self.close_cut_turns, self.check_handoff_waits, self.rest_idle, self.wake_waiting, self.studio.flush_outbox)
            self.stop_event.wait(interval)

    @staticmethod
    def _each(*steps):
        """Run the loop's steps in order. One that fails is tried again next time and stops no other."""
        for step in steps:
            try:
                step()
            except Exception:
                pass

    def _ask_plans(self):
        self.usage.ask(self.brands_in_use())
        # the others too, so the owner sees what is left before choosing one
        self.usage.ask([p for p in self.adapters or {} if self._ready(p)], every=usage_mod.ASK_UNUSED)

    def ask_plans_now(self):
        """Ask again because the owner is looking. The answers show in the state a moment later."""
        self.usage.ask([p for p in self.adapters or {} if self._ready(p)], every=usage_mod.ASK_LOOKING)
        return {"asked": True}

    def _tick_resident(self):
        if not self.usage.unheard():
            self.resident.tick()

    def _tick_explore(self):
        self.playground.tick()
        self.explorer.tick()

    def check_provider_errors(self, projects_root=None):
        """Mark a Claude agent failed when its newest reply is the CLI's own error. The host reads the transcript itself,
        when it changed: the Stop hook can run before the error is written."""
        root = Path(projects_root) if projects_root else Path.home() / ".claude" / "projects"
        seen = self._transcript_seen
        for agent in list(self.studio.agents().values()):
            if agent["provider"] != "claude" or not agent.get("session") or not agent.get("cwd") \
                    or agent.get("failed") or agent.get("stopped"):
                continue
            folder = root / re.sub(r"[^A-Za-z0-9]", "-", str(agent["cwd"]))
            try:
                path = next(iter(sorted(folder.glob(agent["session"] + "*.jsonl"))), None)
                stamp = path.stat().st_mtime_ns if path else None
            except OSError:
                continue
            if path is None or seen.get(agent["id"]) == (str(path), stamp):
                continue
            seen[agent["id"]] = (str(path), stamp)
            error = takama_signal.provider_error(str(path))
            if error:
                self.studio.turn_ended(agent["id"], error=error)

    def reconcile_busy(self):
        """Close a turn whose session ended without saying so, or its seat would hold messages for ever.
        A delivered turn gets ``TURN_LOST_AFTER`` for a late signal, then is uncertain and the seat is held."""
        receipts = self.studio.deliverer.receipts
        for agent in list(self.studio.agents().values()):
            provider = self.adapters.get(agent["provider"])
            if not agent.get("busy") or not agent.get("session") or provider is None or provider.synchronous:
                continue
            open_turns = receipts.open_turns(agent["id"])
            try:
                status = provider.status(agent["session"])
            except Exception:
                continue
            if status.busy:
                continue
            if open_turns:
                last = max(t.get("updated_at") or t.get("reserved_at") or 0 for t in open_turns)
                if receipts.clock() - last < TURN_LOST_AFTER:
                    continue
                self.studio.turn_ended(agent["id"], ok=False)
                self.studio.note(agent["name"] + ": its session ended without finishing its turn; held until "
                                 "Robin checks it", agent=agent["id"], world=agent.get("world"))
                continue
            self.studio.turn_ended(agent["id"])

    def close_cut_turns(self):
        """Close what an earlier host left open, once nothing runs that session any more."""
        for agent in list(self.studio.agents().values()):
            old = [t for t in self.studio.deliverer.receipts.open_turns(agent["id"]) if (t.get("reserved_at") or 0) < self.started_at]
            if old and (not agent.get("session") or launch.survivors(agent["session"]) == []):
                self.studio.close_cut_turns(agent["id"], self.started_at)

    def close(self):
        self.stop_event.set()
        for agent_id in list(self.terms.live()):
            self.terms.stop(agent_id)
        self.pool.shutdown(wait=False)


# -- keys and names kept ---------------------------------------------------------------------------

def load_owner_token(state_root):
    """The owner's key, read from ``owner-token`` or made once. An older ``robin-token`` is renamed, so an open page
    keeps working."""
    owner_file = state_root / "owner-token"
    legacy = state_root / "robin-token"
    if not owner_file.exists() and legacy.exists():
        legacy.rename(owner_file)
    if owner_file.exists():
        return owner_file.read_text().strip()
    owner_token = "owner_" + secrets.token_urlsafe(32)
    old = os.umask(0o077)
    try:
        owner_file.write_text(owner_token)
    finally:
        os.umask(old)
    return owner_token


def install_token(store):
    """This installation's own prefix for NATS subjects, created once."""
    settings = store.tables.get("settings", {})
    if "install" not in settings:
        store.commit({"settings": {"install": "ins_" + secrets.token_hex(8)}})
    return store.tables["settings"]["install"]


# -- running the host ------------------------------------------------------------------------------

VAULT = vault_home.find()
NATS_BINARY = Path(os.environ.get("TAKAMA_NATS_BIN",
                                  Path.home() / "Library/Application Support/TAKAMA/nats/bin/nats-server"))


def start(state_root=None, *, port=PORT, nats_port=NATS_PORT, viewer_port=VIEWER_PORT):
    """Start the store, NATS, the brands, the studio, the API and the loop. Returns (host, server, parts)."""
    capture.OWN_PORTS.update(p for p in (port, nats_port, viewer_port) if p)
    state_root = Path(state_root or default_state_root())
    state_root.mkdir(parents=True, exist_ok=True)
    os.chmod(state_root, 0o700)
    # Brands before NATS: a missing one stops here
    adapters = {"claude": providers.ClaudeCLI(), "codex": providers.CodexCLI()}
    known = {**providers.ADAPTERS, hermes_box.NAME: hermes_box.BoxedHermes}
    for name in provider_registry.names():
        if name not in adapters and name in known:
            try:
                adapters[name] = known[name]()
            except FileNotFoundError:
                pass
    store = CoordinationStore(state_root / "store")
    nats_home = state_root / "nats"
    if not (nats_home / "nats.conf").exists():
        bus.write_config(nats_home, nats_port)
    server = bus.NatsServer(home=nats_home, port=nats_port, binary=NATS_BINARY)
    server.start()
    user, password = bus.read_credentials(nats_home)
    install = install_token(store)
    mail = mailroom.Mailroom(lambda: bus.NatsTransport.connect(server.url, user, password, install, ack_wait=30))
    deliverer = delivery.Deliverer(adapters, attach.AttachWatcher(), TurnReceipts(store))
    studio = studio_mod.Studio(store, threads.ThreadBook(store), mail, deliverer, vault=VAULT)
    deliverer.book = studio.book
    for agent in list(studio.agents().values()):
        studio.book.names[agent["id"]] = agent["name"]
    tokens = Tokens(store)
    owner_token = load_owner_token(state_root)
    host = Host(studio, tokens, owner_token=owner_token, adapters=adapters, vault=VAULT, state_root=state_root)
    # Only here, so tests never open Terminal
    studio.signed_out = host.brand_signed_out
    host.playground.runner = playground_cli.Subscriptions(VAULT)
    # What the last shutdown left unfinished
    host.launches.recover()
    worlds_mod.close_orphans(studio, host._stop_for_close)
    for world_id, record in list(store.tables.get("worlds", {}).items()):
        if record.get("closed"):
            continue
        try:
            studio.ensure_project_room(world_id)
        except OSError:
            pass
    # One canvas for each project
    spatial.gather_stages(store)
    studio.flush_outbox()
    http = host.serve(port=port)
    host.url = "http://127.0.0.1:" + str(http.server_address[1])
    # Seats under an older policy, before anything wakes
    deliverer.policy = launch.POLICY
    unresolved = launch.refresh_all(studio, vault=VAULT, state_root=state_root, host_url=host.url, adapters=host.adapters)
    # What an earlier run left awake, before anything wakes
    host.stop_leftovers()
    host._each(host.close_cut_turns)  # a failure here must not stop the start
    # After older runtimes stop, before any agent runs
    studio.book.adopt(defer_worlds=unresolved)
    threading.Thread(target=http.serve_forever, name="takama-http", daemon=True).start()
    threading.Thread(target=host.check_roster, name="takama-roster", daemon=True).start()
    viewer_http = host.serve_viewer(viewer_port)
    if viewer_http is not None:
        threading.Thread(target=viewer_http.serve_forever, name="takama-viewer", daemon=True).start()
    host.resident.opened()
    threading.Thread(target=host.run_loop, kwargs={"codex": adapters["codex"]}, name="takama-loop",
                     daemon=True).start()
    parts = {"store": store, "nats": server, "mail": mail, "adapters": adapters, "state_root": state_root,
             "url": host.url, "viewer": viewer_http}
    return host, http, parts


def stop(host, http, parts):
    host.close()
    http.shutdown()
    http.server_close()
    if parts.get("viewer") is not None:
        parts["viewer"].shutdown()
        parts["viewer"].server_close()
    parts["mail"].close()
    parts["nats"].stop()
    parts["store"].close()


def serve_until_signal(host, http, parts):
    """Run until Ctrl-C, SIGTERM, a closed Terminal window (SIGHUP) or Close TAKAMA on the page, then stop cleanly.
    Agents stop too, unless the page chose or ``TAKAMA_KEEP_AGENTS`` is 1."""
    done = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: done.set())
    signal.signal(signal.SIGHUP, lambda *_: done.set())
    by_page = False
    try:
        while not done.wait(0.25):
            if host.quit_event.is_set():
                by_page = True
                break
    except KeyboardInterrupt:
        pass
    if not by_page and os.environ.get("TAKAMA_KEEP_AGENTS") != "1":
        _, failed = host.stop_all_sessions()
        for item in failed:
            print("could not stop " + item["name"] + ": " + item["error"])
    stop(host, http, parts)
    return by_page


def close_window(url, run=subprocess.Popen):
    """Close the page and the launcher's Terminal window, after the owner closed TAKAMA on the page.
    Only for a host the launcher started. The helper runs on its own, so the window is idle when it closes."""
    if os.environ.get("TAKAMA_LAUNCHER") != "1" or sys.platform != "darwin":
        return False
    try:
        tty = os.ttyname(0)
    except OSError:
        tty = ""
    return terminal.close_when_idle(tty, url, run=run)


if __name__ == "__main__":
    host, http, parts = start(**from_environment())
    print("TAKAMA: " + parts["url"] + "/#k=" + host.owner_token)
    print("(state " + str(parts["state_root"]) + ")")
    print("Closing this window or Ctrl-C closes TAKAMA and stops its agents (set TAKAMA_KEEP_AGENTS=1 to leave them running).")
    if serve_until_signal(host, http, parts):
        close_window(parts["url"])
