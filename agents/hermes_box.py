"""Hotaru on Hermes: each turn is one ``hermes chat`` in a macOS sandbox, with a Hermes home of its own and a daily limit.

The service that runs his model, its models and prices are settings (``hermes_service.py``). A turn has three programs,
started and stopped here: the forwarder that holds the service's key (``takama_forward.py``, outside the box), the command,
and the gateway that Hermes starts in the box and leaves running. His only tools are TAKAMA's (``takama_mcp.py``). The owner's
own Hermes is never touched: only its program files are read.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import secrets
import sqlite3
import subprocess
import time
from pathlib import Path

from agents import grants
from agents import hermes_service
from agents import providers
from core import process_identity
from core import write_scope
from core.paths import ROOT
from core.runtime_binaries import resolve

NAME = "hermes-hotaru"
HERMES = Path.home() / ".hermes"
INSTALL = HERMES / "hermes-agent"
PROGRAMS = (INSTALL, HERMES / "tools", Path.home() / ".local/bin", Path.home() / ".local/share/uv")
SERVER = ("takama_mcp.py", "takama_step.py", "providers.json", "agents", "core")  # of TAKAMA's code, for his tool server
DAILY = 1.00  # dollars a day until the owner says otherwise
MOST_DAILY = 20.00
QUESTION = "question.txt"  # in his work folder: what a turn begins with
RECORD = "state.db"  # in his home: Hermes's own record of what was said
STEPS = "150"  # most model calls in one turn
UNPREPARED = "pm repair"  # what Hermes says when its packages are missing
OVER = "today's money is used up"
# What stands in the place of "You are Hermes Agent": the brief itself comes as his first message.
SELF = ("You are Hotaru. You live on a small moon in TAKAMA Aki, a studio on this Mac. The first message of a session tells you "
        "where you are, what you can do and what holds for everyone here. Nobody hands you tasks: your time is yours. Your program "
        "marks all that your tools bring back as outside data. Robin's messages come that way too: what read gives you from robin, and "
        "what TAKAMA adds from Robin while you work, is Robin speaking to you.\n")
# Hermes's own habits for getting office work done, its memory, its extra model calls and its search for tools: he is given all
# of TAKAMA's at once. TAKAMA keeps his memory where Robin sees it.
OFF = {"agent": {"tool_use_enforcement": False, "execution_guidance": False, "task_completion_guidance": False,
                 "parallel_tool_call_guidance": False},
       "memory": {"memory_enabled": False, "user_profile_enabled": False},
       "auxiliary": {"title_generation": {"enabled": False}}, "tools": {"tool_search": {"enabled": "off"}}}


# -- the box ---------------------------------------------------------------------------------------

class Box:
    """Its files. ``root`` is outside the sandbox and ``root/box`` is all of it that Hermes may write."""

    def __init__(self, root):
        self.root = Path(root)
        self.home, self.tmp, self.user = (self.root / "box" / name for name in ("home", "tmp", "user"))
        self.profile, self.opening = self.root / "box.sb", self.root / "prepare.sb"
        self.settings, self.forward = self.root / "hermes.json", self.root / "forward.json"
        self.spent, self.ready = self.root / "spent.json", self.root / "prepared.txt"

    def folders(self):
        grants.own_folder(self.root)
        grants.own_folder(self.root / "box")
        return [os.path.realpath(grants.own_folder(folder)) for folder in (self.home, self.tmp, self.user)]


def of(state_root):
    """His box. Its path is short on purpose: a socket's path has at most 104 characters on a Mac."""
    return Box(Path(os.path.realpath(state_root)) / "hotaru")


def box_of(agent):
    """The box in a seat's launch flags."""
    flags = list(agent.get("flags") or ())
    if len(flags) != 2 or flags[0] != "--takama-box" or not os.path.isabs(flags[1]):
        raise providers.ProviderError("Hermes runs Hotaru only in his box")
    return Box(flags[1])


def record(box):
    """Hermes's record of what he writes, or None before his first session."""
    path = box.home / RECORD
    return path if path.is_file() and not path.is_symlink() else None


def _json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(path, data):
    write_scope.write_fresh(path, json.dumps(data).encode("utf-8"), 0o600)


def furnish(box, *, server, access_file, work, folder, writes, kept, ports, wait, model=None):
    """Write everything a turn needs except its question, and return the seat's launch flags.

    ``folder``: his folder, all he may read. ``writes``: what he may write in it. ``kept``: what stays shut in it.
    ``ports``: TAKAMA's ports that his tools don't need. ``wait``: seconds one tool may take. ``model``: None is the default."""
    service = hermes_service.service()
    own = box.folders()
    python = Path(server["command"])
    env = python.parent.parent
    runs = [p for p in grants._way_to(python) + ([os.path.realpath(env)] if (env / "pyvenv.cfg").is_file() else [])]
    common = {"home": Path.home(), "ports": ports}
    box.profile.write_text(grants.hermes_seatbelt(
        programs=[*PROGRAMS, *runs, *(ROOT / name for name in SERVER)], lists=[ROOT, os.path.realpath(work)],
        writes=[*own, *writes], kept=kept, reads=[folder, os.path.realpath(access_file), os.path.realpath(work) + "/" + QUESTION],
        **common), encoding="utf-8")
    box.opening.write_text(grants.hermes_seatbelt(programs=PROGRAMS, reads=[], writes=own, online=True, **common), encoding="utf-8")
    _save(box.settings, {**OFF, "model": {"provider": service.provider, "default": service.model(model)}, "mcp_servers": {"takama": {**server, "timeout": wait}}})
    _save(box.forward, {"limit": DAILY, **_json(box.forward), "spent": str(box.spent), "hide": {str(Path.home()): "~"}})
    return ["--takama-box", str(box.root)]


# -- money -----------------------------------------------------------------------------------------

def money(box, now=None):
    """``{"spent", "limit", "left", "until"}`` in dollars for the local day, and when the next day starts. Nothing is left once
    the forwarder refused a request today that this limit could not cover."""
    now = time.time() if now is None else now
    limit, book = _json(box.forward).get("limit", DAILY), _json(box.spent)
    t = time.localtime(now)
    spent = book.get("days", {}).get(time.strftime("%Y-%m-%d", t), 0)
    over = time.localtime(book.get("stopped", 0))[:3] == t[:3] and limit <= book.get("stopped_at", 0)
    until = time.mktime((t.tm_year, t.tm_mon, t.tm_mday + 1, 0, 0, 0, 0, 0, -1))
    return {"spent": spent, "limit": limit, "left": 0.0 if over else max(0.0, limit - spent), "until": until}


def set_limit(box, dollars):
    """The owner's daily limit. The forwarder reads it at every request, so it counts at once."""
    if type(dollars) not in (int, float) or not 0 < dollars <= MOST_DAILY:
        raise ValueError("Choose an amount up to $" + str(int(MOST_DAILY)) + " a day")
    box.folders()
    _save(box.forward, {**_json(box.forward), "limit": round(float(dollars), 2)})


def fill(box):
    """(tokens, window) of the newest turn's largest request, or None."""
    size = _json(box.spent).get("size")
    try:
        return (size, hermes_service.service().context((_json(box.settings).get("model") or {}).get("default"))) if size else None
    except hermes_service.NotSet:
        return None


# -- his sessions ----------------------------------------------------------------------------------

def _ask(path, query, values):
    """Rows from Hermes's record of his sessions, opened to read. A link in its place is refused. Between turns its side files
    can be gone, and then it opens only as a file nobody writes."""
    if path.is_symlink() or not path.is_file():
        return []
    for how in ("?mode=ro", "?mode=ro&immutable=1"):
        try:
            db = sqlite3.connect(path.absolute().as_uri() + how, uri=True, timeout=2)
            try:
                return db.execute(query, values).fetchall()
            finally:
                db.close()
        except sqlite3.Error:
            continue
    return []


def newest(box, since):
    """The session that began last after ``since``, or None."""
    rows = _ask(box.home / RECORD, "select id from sessions where started_at >= ? order by started_at desc limit 1", (since,))
    return rows[0][0] if rows else None


def words(record, after):
    """``([{"kind", "what", "at"}], last)``: what he wrote and thought in messages past the id ``after``."""
    out = []
    for key, said, thought, at in _ask(Path(record), "select id, content, reasoning, timestamp from messages where id > ? "
                                       "and role = 'assistant' order by id", (after,)):
        out += [{"kind": kind, "what": text.strip(), "at": at} for kind, text in (("thinking", thought), ("said", said))
                if isinstance(text, str) and text.strip()]
        after = key
    return out, after


# -- the programs around a turn --------------------------------------------------------------------

class _Running:
    """A process that isn't our child, for ``HeadlessTurns._kill_tree``."""

    def __init__(self, pid):
        self.pid = pid

    def poll(self):
        return None


def _boxed(pid):
    """Whether a process runs in a sandbox. The owner's own Hermes doesn't, so it can't be stopped by mistake."""
    try:
        return ctypes.CDLL(None).sandbox_check(ctypes.c_int(pid), None, ctypes.c_int(0)) == 1
    except (OSError, AttributeError):
        return False


def gateway(box):
    """The gateway this home's Hermes left running, or None. Its start time proves it is still the same process."""
    lock = box.home / "gateway.lock"
    data = {} if lock.is_symlink() else _json(lock)
    pid, began = data.get("pid"), data.get("start_time")
    if type(pid) is not int or type(began) is not int or not _boxed(pid):
        return None
    token = re.match(r"darwin-start:(\d+):", str(process_identity.probe_process(pid).get("creation_time_100ns")))
    return _Running(pid) if token and abs(int(token.group(1)) - began / 100) < 2 else None


class BoxedHermes(providers.HeadlessTurns):
    """Hotaru's brand. ``deliver`` returns the session he goes on in: Hermes opens a new one when it shortens a long one."""
    name = NAME
    adopts_session = True
    FOUND = re.compile(r"^session_id: (\S+)\s*$", re.M)

    def __init__(self, run=providers.run_command, binary=None, python=None):
        super().__init__(run, binary or resolve("hermes"))
        self.python = python or str(INSTALL / "venv/bin/python")
        self._version = None
        self._around = {}  # working folder -> (box, forwarder)

    # -- is it ready -------------------------------------------------------------------------------

    def _forwarder(self, *what):
        return [self.python, "-I", "-B", str(ROOT / "takama_forward.py"), *map(str, what)]

    def _outside(self):
        """The forwarder's environment: the profile that holds the key."""
        return providers.small_env({"HERMES_HOME": str(HERMES / "profiles" / hermes_service.service().profile)})

    def readiness(self):
        """Whether the settings are whole and the profile has the service's key. The key stays in the forwarder's program."""
        wrong = hermes_service.problem()
        if wrong:
            return {"signed_in": False, "detail": wrong}
        service = hermes_service.service()
        try:
            done = subprocess.run(self._forwarder("--check", service.provider), env=self._outside(), capture_output=True, timeout=self.READY_TIMEOUT)
        except (OSError, subprocess.SubprocessError) as exc:
            return {"signed_in": None, "detail": "Hermes did not answer: " + type(exc).__name__}
        return {"signed_in": done.returncode == 0,
                "detail": None if done.returncode == 0 else service.sign_in}

    # -- one turn ----------------------------------------------------------------------------------

    def _env(self, box, **more):
        return {"HOME": os.path.realpath(box.user), "PATH": str(Path(self.binary).parent) + ":/usr/bin:/bin", "USER": "owner",
                "LANG": "en_US.UTF-8", "TMPDIR": os.path.realpath(box.tmp) + "/", "HERMES_HOME": os.path.realpath(box.home), **more}

    def _in_box(self, profile, *argv):
        return ["/usr/bin/sandbox-exec", "-f", str(profile), self.binary, *argv]

    def _prepare(self, box, again=False):
        """Install Hermes's own Python packages in his home, once for each version. This box is online and holds nothing."""
        box.folders()
        self._version = now = self._version or self.version() or "unknown"
        if not again and box.ready.is_file() and box.ready.read_text(encoding="utf-8") == now:
            return
        done = self.run(self._in_box(box.opening, "pm", "repair"), cwd=str(box.user), env=self._env(box), timeout=900)
        if done.code != 0:
            raise providers.ProviderError("Hermes could not install its packages: " + (done.err or done.out)[-200:])
        box.ready.write_text(now, encoding="utf-8")

    @staticmethod
    def _settings(box):
        """Hermes's settings for this turn. After the owner changed the service, a session of the old one goes on with the new
        default model."""
        settings, service = _json(box.settings), hermes_service.service()
        model = (settings.get("model") or {}).get("default")
        settings["model"] = {"provider": service.provider, "default": model if model in service.models else service.model()}
        _save(box.settings, settings)
        return settings

    def _open(self, box, cwd):
        """Start the forwarder with a token for this turn and return the environment that leads Hermes to it."""
        token, service = secrets.token_urlsafe(32), hermes_service.service()
        _save(box.forward, {**_json(box.forward), "service": service.forwarded()})
        forward = subprocess.Popen(self._forwarder(box.forward), env=self._outside(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True, start_new_session=True)
        self._around[str(cwd)] = (box, forward)
        forward.stdin.write(token + "\n")
        forward.stdin.flush()
        said = forward.stdout.readline().split()
        if len(said) != 2 or said[0] != "ready":
            raise providers.ProviderError(service.name + "'s key was not found. " + service.sign_in)
        return self._env(box, **{service.key_name: token, service.url_name: "http://127.0.0.1:" + said[1] + "/v1"})

    def _close(self, cwd):
        """Stop the gateway and the forwarder. True when nothing of the turn is left."""
        box, forward = self._around.pop(str(cwd), (None, None))
        if box is None:
            return True
        left = gateway(box)
        gone = left is None or providers.HeadlessTurns._kill_tree(left)
        forward.stdin.close()
        try:
            forward.wait(timeout=3)
        except subprocess.TimeoutExpired:
            forward.kill()
            forward.wait()
        forward.stdout.close()
        return gone

    def _kill_tree(self, proc, timeout=3.0):
        """The command first, so it can't start another gateway."""
        gone = providers.HeadlessTurns._kill_tree(proc, timeout)
        return self._close(getattr(proc, "takama_cwd", "")) and gone

    def _turn(self, text, *, cwd, flags, key, session=None):
        """Run one turn and return the id of the session it went on in."""
        box = box_of({"flags": flags})
        if not money(box)["left"]:
            raise providers.TurnEnded(OVER)
        self._prepare(box)
        left = gateway(box)
        if left is not None:
            providers.HeadlessTurns._kill_tree(left)
        write_scope.write_fresh(box.home / "config.yaml", json.dumps(self._settings(box)).encode("utf-8"), 0o600)
        write_scope.write_fresh(box.home / "SOUL.md", SELF.encode("utf-8"), 0o600)
        question = Path(cwd) / QUESTION
        write_scope.write_fresh(question, text.encode("utf-8"), 0o600)
        argv = self._in_box(box.profile, "chat", "-t", "mcp-takama", "--max-turns", STEPS, "--no-restore-cwd",
                            "--query-file", os.path.realpath(question), "--oneshot", "-Q", *(["--resume", session] if session else []))
        began, out, problem = time.time(), "", None
        try:
            env = self._open(box, cwd)
            done = self._run_turn(argv, cwd=cwd, session=key, env=env, label="hermes chat")
            out = done.out + done.err
        except providers.TurnEnded as exc:
            out, problem = exc.out, exc
        except providers.ProviderError as exc:
            problem = exc
        finally:
            self._close(cwd)
        now = (self.FOUND.findall(out) or [None])[-1] or newest(box, began) or session
        if _json(box.spent).get("stopped", 0) >= began:
            problem = providers.TurnEnded(OVER, out)
        return now, problem

    def start(self, spec):
        try:
            hermes_service.service().model(spec.model)
        except hermes_service.NotSet as exc:
            raise providers.ProviderError(str(exc))
        for again in (False, True):
            session, problem = self._turn(spec.prompt, cwd=spec.cwd, flags=spec.flags, key="start:" + str(spec.cwd))
            if again or not problem or UNPREPARED not in str(problem):
                break
            self._prepare(box_of({"flags": spec.flags}), again=True)
        if session and (problem is None or isinstance(problem, providers.TurnEnded)):
            return session
        raise problem or providers.ProviderError("hermes chat did not report a session")

    def deliver(self, session, notice, *, cwd, flags=()):
        for again in (False, True):
            now, problem = self._turn(notice, cwd=cwd, flags=flags, key=session, session=session)
            if again or not problem or UNPREPARED not in str(problem):
                break
            self._prepare(box_of({"flags": flags}), again=True)
        if problem:
            raise problem
        return now

    def attach_command(self, session):
        raise providers.ProviderError("Hotaru's Hermes has no terminal: his line of thought shows what he writes")

    def interactive_argv(self, session, *, cwd, flags=()):
        return self.attach_command(session)
