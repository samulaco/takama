"""Runs each brand's own command line: Claude Code, Codex, Hermes and Gemini (agy).

Every command goes through ``run``, which tests replace. TAKAMA never draws a terminal of its own: the owner opens
the real session with ``attach_command``. Hermes runs only without tools, behind a switch.
"""
from __future__ import annotations

import glob
import json
import os
import re
import shlex
import signal
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from agents import term
from core import costs
from core import write_scope
from core.paths import ROOT
from core.runtime_binaries import resolve


# -- running one command ---------------------------------------------------------------------------

@dataclass
class Completed:
    """What one command gave back."""
    code: int
    out: str
    err: str = ""


def small_env(extra=None):
    """All a brand's command gets of the environment, so the host's secrets stay out, and ``extra``."""
    base = {k: os.environ[k] for k in ("HOME", "PATH", "USER", "LANG") if k in os.environ}
    return {**base, "TERM": "xterm-256color", **(extra or {})}


def run_command(argv, *, cwd=None, env=None, timeout=300, say=None):
    """Run one command. It reads ``say``; without it its stdin is closed, or ``codex exec`` waits on it."""
    heard = {"stdin": subprocess.DEVNULL} if say is None else {"input": say}
    proc = subprocess.run(argv, cwd=cwd, env=small_env(env), capture_output=True, text=True, timeout=timeout, **heard)
    return Completed(proc.returncode, proc.stdout, proc.stderr)


QUIET_LIMIT = 30 * 60  # seconds without a sign of work
TURN_LIMIT = 2 * 60 * 60  # seconds in all
WATCH = 5.0  # seconds between two looks at a turn
CLAUDE_TOKEN_FILE = os.path.expanduser("~/Library/Application Support/TAKAMA/aki/claude-oauth-token")


def claude_env(path=None):
    """The owner's long-lived Claude token, or {} when there is none or others can read its file.
    Read at call time: never log, store or show it."""
    path = path or os.environ.get("TAKAMA_CLAUDE_TOKEN_FILE") or CLAUDE_TOKEN_FILE
    try:
        if os.stat(path).st_mode & 0o077:
            return {}
        with open(path, encoding="utf-8") as handle:
            token = handle.read().strip()
    except OSError:
        return {}
    return {"CLAUDE_CODE_OAUTH_TOKEN": token} if token else {}


class ProviderError(Exception):
    """The command failed or returned something TAKAMA cannot read."""


class TurnEnded(ProviderError):
    """TAKAMA ended a turn itself: the seat rests and its next message continues the session.
    ``out`` is what the turn had printed."""

    def __init__(self, why, out=""):
        super().__init__(why)
        self.out = out


class CallCapped(ProviderError):
    """A brand with counted calls (Hermes) refused one before any process started. The message is one plain sentence."""


@dataclass
class LaunchSpec:
    """What the host decided to launch. The flags come from ``grants.compile_flags``."""
    name: str
    cwd: str
    prompt: str
    model: str | None = None
    flags: list = field(default_factory=list)
    task: str | None = None  # what this start's call counts under


@dataclass
class Status:
    alive: bool  # a process holds the session now
    busy: bool  # a turn is in progress


# -- what every brand does -------------------------------------------------------------------------

class Provider:
    name = "base"
    # ``deliver`` returns only when the turn has finished.
    synchronous = False
    # Why TAKAMA must not run this brand now, or None.
    blocked = None
    # Calls are counted per task: ``deliver`` takes ``task=``.
    counts_calls = False

    def __init__(self, run=run_command, binary=None):
        self.run = run
        self.binary = binary or resolve(self.name)

    @staticmethod
    def effort_flags(level):
        """What sets how hard its model thinks. They stay with the agent's other flags, so every turn passes them again."""
        return []

    def call_env(self):
        """Extra environment for this brand's commands."""
        return {}

    READY_TIMEOUT = 20
    # Its own sign-in and update commands, after the binary; None when TAKAMA cannot open one.
    SIGNIN = None
    UPDATE = None

    def version(self):
        """The command's own version line, or None. Never a model call."""
        try:
            result = self.run([self.binary, "--version"], env=self.call_env() or None, timeout=self.READY_TIMEOUT)
        except (OSError, subprocess.SubprocessError, TypeError):
            return None
        lines = (getattr(result, "out", "") or "").strip().splitlines()
        return lines[0].strip()[:60] if getattr(result, "code", 1) == 0 and lines else None

    MODELS_TIMEOUT = 8

    def models(self):
        """The models this brand's own command offers on the owner's account now, as [{id, label, older?}], best first. [] when
        it lists none or does not answer. Never a model call."""
        return []

    def _ask(self, argv, **how):
        """What a command prints, or "" when it fails."""
        try:
            result = self.run([self.binary] + argv, env=self.call_env() or None, timeout=self.MODELS_TIMEOUT, **how)
        except (OSError, subprocess.SubprocessError, TypeError):
            return ""
        return result.out if getattr(result, "code", 1) == 0 else ""

    def app_managed(self):
        """Whether the command ships inside a Mac app, which then updates it."""
        return ".app/Contents/" in str(self.binary or "")

    def readiness(self):
        """Whether the brand is signed in on this Mac: {signed_in: True, False or None, detail}. Never a model call."""
        return {"signed_in": None, "detail": "no sign-in check for " + self.name}

    def _refuse_if_blocked(self):
        if self.blocked:
            raise ProviderError(self.blocked)

    def _ready_from(self, argv, signed_in, problem):
        """Run one cheap status command and read the answer with ``signed_in(result)``."""
        try:
            result = self.run([self.binary] + argv, env=self.call_env() or None, timeout=self.READY_TIMEOUT)
        except (OSError, subprocess.SubprocessError) as exc:
            return {"signed_in": None, "detail": self.name + " " + argv[0] + " did not answer: " + type(exc).__name__}
        try:
            ok = signed_in(result)
        except (ValueError, AttributeError, TypeError):
            ok = None
        return {"signed_in": ok, "detail": None if ok else problem}

    def start(self, spec: LaunchSpec) -> str:
        raise NotImplementedError

    def status(self, session: str) -> Status:
        raise NotImplementedError

    def deliver(self, session: str, notice: str, *, cwd: str, flags=()) -> str:
        """Start one turn carrying ``notice``. Returns the brand's own reference to it."""
        raise NotImplementedError

    def enqueue(self, session: str, notice: str) -> bool:
        """Put ``notice`` in the brand's own mailbox. False when it has none."""
        return False

    def attach_command(self, session: str) -> list:
        raise NotImplementedError

    def stop(self, session: str) -> None:
        raise NotImplementedError

    def _call(self, argv, **kwargs):
        extra = self.call_env()
        if extra:
            kwargs["env"] = {**(kwargs.get("env") or {}), **extra}
        result = self.run([self.binary] + argv, **kwargs)
        if result.code != 0:
            raise ProviderError(self.name + " " + argv[0] + " failed: " + (result.err or result.out)[-300:])
        return result


# -- Claude ----------------------------------------------------------------------------------------

class ClaudeCLI(Provider):
    """Claude Code background sessions: ``--bg``, ``agents --json``, ``attach``, stop and resume.
    There is no mailbox: an idle session is woken by stop and resume, never while the owner is attached."""
    name = "claude"
    BACKGROUNDED = re.compile(r"backgrounded · ([0-9a-f]{8})")
    SIGNIN = ["auth", "login"]
    UPDATE = ["update"]
    # A wake gives the session a new id, and the studio follows it.
    adopts_session = True
    needs_live_process = True

    def call_env(self):
        return claude_env()

    def logged_in(self):
        """False only when Claude itself says it is logged out. Never a model call."""
        try:
            return json.loads(self._call(["auth", "status"]).out).get("loggedIn") is not False
        except (ProviderError, ValueError, AttributeError):
            return True

    @staticmethod
    def effort_flags(level):
        return ["--effort", level]

    def readiness(self):
        return self._ready_from(["auth", "status"], lambda r: json.loads(r.out).get("loggedIn") is not False,
                                "Claude is signed out: run claude in Terminal and type /login")

    # Opens a session, asks what it offers and closes it, as Claude's own SDK does. No message is sent, so no model runs.
    HELLO = json.dumps({"type": "control_request", "request_id": "models", "request": {"subtype": "initialize"}}) + "\n"
    LISTING = ["-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--strict-mcp-config",
               "--setting-sources", "", "--no-session-persistence"]

    def models(self):
        """``opus`` and the like are the newest of their kind; the label says which that is today. The answer also names the
        owner's account: only the models are read from it."""
        for line in self._ask(self.LISTING, say=self.HELLO).splitlines():
            try:
                listed = json.loads(line)["response"]["response"]["models"]
                return [{"id": m["value"], "label": m.get("displayName") or m["value"], **({"older": True} if m.get("overflow") else {}),
                         "efforts": [{"id": level} for level in m.get("supportedEffortLevels") or []]}
                        for m in listed if m["value"] != "default"]
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
        return []

    USAGE = json.dumps({"type": "control_request", "request_id": "usage", "request": {"subtype": "get_usage", "skip_behaviors": True}}) + "\n"

    def plan_limits(self, now):
        """How full the owner's Claude plan is, use outside TAKAMA included, or None. The question Claude's own app asks; no
        message is sent, so no model runs. A version that does not know it answers with an error, and the status lines count."""
        import usage
        for line in self._ask(self.LISTING, say=self.HELLO + self.USAGE).splitlines():
            try:
                answer = json.loads(line)["response"]
                if answer["request_id"] == "usage":
                    return usage.claude_reading(answer.get("response"), now)
            except (ValueError, KeyError, TypeError):
                continue
        return None

    def start(self, spec):
        """Start a background session. ``--`` ends the options, or --add-dir would swallow the prompt."""
        if not self.logged_in():
            raise ProviderError("Claude is logged out on this Mac. Run `claude` in Terminal, type /login, "
                                "then try again.")
        argv = ["--bg", "-n", spec.name] + (["--model", spec.model] if spec.model else []) + spec.flags + ["--", spec.prompt]
        match = self.BACKGROUNDED.search(self._bg(argv, cwd=spec.cwd).out)
        if not match:
            raise ProviderError("claude --bg did not report a session id")
        return match.group(1)

    _BG_LOCK = threading.Lock()
    _bg_last = 0.0
    BG_GAP = 2.0
    TRANSCRIPTS = Path.home() / ".claude" / "projects"

    def _bg(self, argv, *, cwd, sleep=time.sleep):
        """Run a background start or resume, one at a time and ``BG_GAP`` apart: two at once can lose one."""
        with ClaudeCLI._BG_LOCK:
            wait = ClaudeCLI._bg_last + self.BG_GAP - time.monotonic()
            if wait > 0:
                sleep(wait)
            try:
                return self._call(argv, cwd=cwd)
            finally:
                ClaudeCLI._bg_last = time.monotonic()

    def _last_ran(self, cwd, *, not_=None):
        """The newest session with a transcript in ``cwd``'s folder, other than ``not_``, or None.
        One that crashed before it started has no conversation to resume, so the one before it is."""
        folder = Path(self.TRANSCRIPTS) / re.sub(r"[^A-Za-z0-9]", "-", str(cwd))
        try:
            logs = sorted(folder.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            return None
        for log in logs:
            if log.stem != not_:
                return log.stem
        return None

    def _listing(self):
        return json.loads(self._call(["agents", "--json", "--all"]).out or "[]")

    def _record(self, session):
        for item in self._listing():
            if item.get("id") == session or item.get("sessionId") == session:
                return item
        return None

    def status(self, session):
        item = self._record(session)
        if item is None:
            raise ProviderError("unknown claude session " + session)
        return Status(alive=bool(item.get("pid")), busy=item.get("status") == "busy")

    def deliver(self, session, notice, *, cwd, flags=()):
        """Stop the session and resume it with the notice. Returns the new id it goes on under.
        The launch flags are passed again: a resumed process has only those of its own command line."""
        item = self._record(session)
        if item is None:
            raise ProviderError("unknown claude session " + session)
        if item.get("pid"):
            self._call(["stop", session])
            self._wait_stopped(session)
        source = item["sessionId"]
        if item.get("state") == "failed":
            source = self._last_ran(cwd, not_=source) or source
        out = self._bg(["--bg", "--resume", source] + list(flags) + ["--", notice], cwd=cwd).out
        match = self.BACKGROUNDED.search(out)
        if not match:
            raise ProviderError("claude resume did not confirm the wake")
        return match.group(1)

    STOP_WAIT = 10.0

    def _wait_stopped(self, session, sleep=time.sleep):
        """Wait until the process is gone: resuming a live session would start a copy."""
        deadline = time.monotonic() + self.STOP_WAIT
        while time.monotonic() < deadline:
            item = self._record(session)
            if item is None or not item.get("pid"):
                return
            sleep(0.25)
        raise ProviderError("claude stop did not end " + session + " within " + str(int(self.STOP_WAIT)) + " s")

    def attach_command(self, session):
        return [self.binary, "attach", session]

    def interactive_argv(self, session, *, cwd, flags=()):
        """A view of the running session. Open it only while that has a process: attach would restart it without its
        limits."""
        return self.attach_command(session)

    def alive(self, session):
        item = self._record(session)
        return bool(item and item.get("pid"))

    def live_sessions(self):
        """Every session with a live process, by short and full id, from one listing. Never a model call."""
        return {i for item in self._listing() if item.get("pid") for i in (item.get("id"), item.get("sessionId")) if i}

    def idle_sessions(self):
        """(id, folder) of every background session that has a live process and is not working."""
        return [(item["id"], item.get("cwd") or "") for item in self._listing()
                if item.get("id") and item.get("pid") and item.get("kind") == "background" and item.get("status") == "idle"]

    def stop(self, session):
        self._call(["stop", session])
        self._wait_stopped(session)


# -- brands with one-process turns -----------------------------------------------------------------

class HeadlessTurns(Provider):
    """Brands whose turn is one process TAKAMA starts, waits for and can interrupt."""
    synchronous = True
    needs_live_process = False

    def __init__(self, run=run_command, binary=None):
        super().__init__(run, binary)
        self._live = {}  # session -> its running process
        self._ending = {}  # session -> why TAKAMA ends its turn
        self.on_step = None  # the host's on_step(cwd, words)
        self.on_files = None  # the host's on_files(cwd, paths)
        self.last_step = None  # the host's last_step(cwd), a Unix time

    def status(self, session):
        """Always idle: TAKAMA tracks the turns it runs, and ``attach.py`` finds open terminals."""
        return Status(alive=False, busy=False)

    def step_words(self, line):
        """One line of a turn's output as a short step for the owner, or None. Never file contents."""
        return None

    def step_files(self, line):
        """Words in one line of a turn's output that could be file paths. The host checks each."""
        return []

    def _finish(self, proc):
        """Wait for a turn and return (out, err), telling the host each step. Past its limits it raises ``TurnEnded``."""
        out, err = [], []
        started = heard = time.time()

        def listen():
            nonlocal heard
            for line in proc.stdout:
                out.append(line)
                heard = time.time()
                try:
                    words = self.step_words(line) if self.on_step else None
                    if words:
                        self.on_step(proc.takama_cwd, words)
                    files = self.step_files(line) if self.on_files else []
                    if files:
                        self.on_files(proc.takama_cwd, files)
                except Exception:
                    pass
        readers = [threading.Thread(target=listen, daemon=True),
                   threading.Thread(target=lambda: err.append(proc.stderr.read()), daemon=True)]
        for reader in readers:
            reader.start()
        why = None
        while why is None:
            try:
                proc.wait(timeout=WATCH)
                break
            except subprocess.TimeoutExpired:
                why = self._overdue(started, max(heard, (self.last_step and self.last_step(proc.takama_cwd)) or 0))
        if why:
            self._kill_tree(proc)
        for reader in readers:
            reader.join(timeout=5)
        for pipe, reader in zip((proc.stdout, proc.stderr), readers):
            if not reader.is_alive():
                pipe.close()
        if why:
            raise TurnEnded(why, "".join(out))
        return "".join(out), "".join(err)

    @staticmethod
    def _overdue(started, heard):
        """Why a turn that began at ``started`` and last showed work at ``heard`` should end now, or None."""
        now = time.time()
        if now - heard >= QUIET_LIMIT:
            return "it showed no sign of work for " + str(QUIET_LIMIT // 60) + " minutes"
        if now - started >= TURN_LIMIT:
            return "it had worked for " + str(TURN_LIMIT // 3600) + " hours"
        return None

    def _run_turn(self, argv, *, cwd, session, env=None, label=None):
        """Run ``argv``, binary included, as a turn ``stop`` can interrupt."""
        label = label or (self.name + " turn")
        proc = subprocess.Popen(argv, cwd=cwd, env=small_env(env), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                start_new_session=True)
        proc.takama_cwd = cwd
        self._live[session] = proc
        try:
            out, err = self._finish(proc)
        finally:
            if self._live.get(session) is proc:
                del self._live[session]
            ended = self._ending.pop(session, None)
        if ended:
            raise TurnEnded(ended, out)
        if proc.returncode != 0:
            raise ProviderError(label + " failed: " + (self.failure_words(out) or (err or out)[-300:]))
        return Completed(proc.returncode, out, err)

    def failure_words(self, out):
        """Why a turn failed, from what the command printed as events, or None."""
        return None

    def stop(self, session):
        """Interrupt a running turn and wait until its process tree is gone."""
        proc = self._live.get(session)
        if proc is not None and not self._kill_tree(proc):
            raise ProviderError(self.name + " turn for " + session + " did not stop")

    def end(self, session, why):
        """End a running turn because TAKAMA decided so: the seat rests, nothing is uncertain."""
        proc = self._live.get(session)
        if proc is not None and session not in self._ending:
            self._ending[session] = why
            self._kill_tree(proc)

    @staticmethod
    def _kill_tree(proc, timeout=3.0):
        tree = [proc.pid] + term.descendants(proc.pid)
        for sig in (signal.SIGTERM, signal.SIGKILL):
            for target in tree:
                try:
                    os.kill(target, sig)
                except (ProcessLookupError, PermissionError):
                    pass
            try:
                os.killpg(proc.pid, sig)
            except (ProcessLookupError, PermissionError):
                pass
            deadline = time.monotonic() + timeout / 2
            while time.monotonic() < deadline:
                proc.poll()
                if not any(term._pid_alive(target) for target in tree):
                    return True
                time.sleep(0.05)
        return not any(term._pid_alive(target) for target in tree)


class RepliesPosted(HeadlessTurns):
    """Brands without TAKAMA's tools: the host posts each turn's reply for the seat."""
    terminal_is_view = True

    def __init__(self, run=run_command, binary=None):
        super().__init__(run, binary)
        self.replies = {}  # session -> its latest reply

    def take_reply(self, session):
        """The session's latest reply, once."""
        return self.replies.pop(session, None)


# -- steps in plain words --------------------------------------------------------------------------

PROGRAMS = (("Cutting video", ("ffmpeg", "ffprobe")), ("Running a script", ("python", "python3", "node", "uv", "npm", "npx")),
            ("Looking through files", ("ls", "find", "rg", "grep", "cat", "sed", "head", "tail", "wc", "stat", "tree", "awk")),
            ("Checking the history", ("git",)))


def codex_step(item):
    """A Codex item in a few words for the owner. A command gives only its program, never its text."""
    kind = item.get("type")
    if kind == "command_execution":
        words = re.findall(r"[A-Za-z0-9_./-]+", str(item.get("command") or ""))
        names = [w.rsplit("/", 1)[-1] for w in words]
        names = [n for n in names if n not in ("bash", "zsh", "sh", "cd", "env", "-lc", "-c")]
        for said, programs in PROGRAMS:
            if any(n in programs for n in names[:6]):
                return said
        return "Running a command"
    if kind == "file_change":
        paths = [str(c.get("path") or "").rsplit("/", 1)[-1] for c in item.get("changes") or [] if isinstance(c, dict)]
        paths = [p for p in paths if p]
        return "Editing " + paths[0] + (" and " + str(len(paths) - 1) + " more" if len(paths) > 1 else "") if paths else "Editing files"
    if kind == "web_search":
        query = " ".join(str(item.get("query") or "").split())
        return "Looking up “" + query[:70] + "”" if query else "Looking something up"
    if kind == "mcp_tool_call":
        tool = str(item.get("tool") or "")
        return "Using " + tool.replace("_", " ") if tool else None
    if kind == "todo_list":
        left = [i for i in item.get("items") or [] if isinstance(i, dict) and not i.get("completed")]
        return " ".join(str(left[0].get("text") or "").split())[:100] or None if left else None
    return "Thinking" if kind == "reasoning" else None


def codex_files(item):
    """Paths a finished Codex item names: files it changed, or words of its command that look like paths.
    A command can hold another in quotes, so it is split up to three times."""
    if item.get("type") == "file_change":
        return [str(c["path"]) for c in item.get("changes") or [] if isinstance(c, dict) and c.get("path")]
    if item.get("type") != "command_execution":
        return []
    words, out = [str(item.get("command") or "")], []
    for _ in range(3):
        split = []
        for word in words:
            try:
                split += shlex.split(word) if " " in word else [word]
            except ValueError:
                split.append(word)
        out += split
        words = [w for w in split if " " in w]
    out = [w.strip(";|&()") for w in out]
    return list(dict.fromkeys(w for w in out if "/" in w and len(w) <= 1000 and "\n" not in w))[:40]


# -- Codex -----------------------------------------------------------------------------------------

class CodexCLI(HeadlessTurns):
    """Codex sessions: ``exec --json`` to start, ``queue`` as a mailbox, ``exec resume`` for one turn.
    A queued message reaches an open terminal at once."""
    name = "codex"
    SIGNIN = ["login"]
    UPDATE = ["update"]

    def __init__(self, run=run_command, binary=None, sessions_root=None):
        super().__init__(run, binary)
        self.sessions_root = sessions_root or os.path.expanduser("~/.codex/sessions")
        self._finished = {}  # rollout -> (bytes read, when its newest finished turn ended)

    @staticmethod
    def effort_flags(level):
        """As a setting: ``exec`` and both kinds of ``resume`` take it, and only ``exec`` has an option for it."""
        return ["-c", "model_reasoning_effort=" + json.dumps(level)]

    def readiness(self):
        return self._ready_from(["login", "status"], lambda r: r.code == 0 and "logged in" in (r.out + r.err).lower(),
                                "Codex is signed out: open the ChatGPT app, or run codex login in Terminal")

    def models(self):
        """What the command lists for the owner's account. It asks OpenAI for the newest list itself."""
        try:
            listed = [m for m in json.loads(self._ask(["debug", "models"]))["models"] if m.get("visibility") == "list"]
            listed.sort(key=lambda m: m["priority"] if isinstance(m.get("priority"), (int, float)) else 1e9)
            return [{"id": m["slug"], "label": m.get("display_name") or m["slug"], "efforts": [
                {"id": level["effort"], "about": level.get("description")} for level in m.get("supported_reasoning_levels") or []]}
                    for m in listed]
        except (ValueError, KeyError, TypeError, AttributeError):
            return []

    def plan_limits(self, now):
        """How full the owner's Codex plan is, his own use included, or None. Never a model call."""
        import usage
        if self.run is not run_command:
            return None
        return usage.codex_reading(usage.codex_limits(self.binary), now)

    def completed_since(self, session, since_iso):
        """Whether the thread's rollout records a finished turn after ``since_iso``."""
        paths = glob.glob(os.path.join(self.sessions_root, "*", "*", "*", "rollout-*-" + session + ".jsonl"))
        return any(self._last_finished(path) > since_iso for path in paths)

    def _last_finished(self, path):
        """When a rollout's newest finished turn ended, or "". Reads only what was added since the last look."""
        read, newest = self._finished.get(path, (0, ""))
        if os.path.getsize(path) < read:
            read, newest = 0, ""
        with open(path, "rb") as handle:
            handle.seek(read)
            for line in handle:
                if not line.endswith(b"\n"):
                    break
                read += len(line)
                if b'"task_complete"' in line:
                    try:
                        newest = max(newest, json.loads(line).get("timestamp", ""))
                    except ValueError:
                        pass
        self._finished[path] = (read, newest)
        return newest

    def start(self, spec):
        """Start a thread and return its id. A first turn that TAKAMA ended has made one too."""
        argv = ["exec", "--json", "-C", spec.cwd] + (["-m", spec.model] if spec.model else []) + spec.flags + [spec.prompt]
        try:
            out = self._exec(argv, cwd=spec.cwd, session="start:" + str(spec.cwd)).out
        except TurnEnded as exc:
            out = exc.out
        for line in out.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") == "thread.started" and event.get("thread_id"):
                return event["thread_id"]
        raise ProviderError("codex exec did not report a thread id")

    def enqueue(self, session, notice):
        self._call(["queue", "--thread", session, "--message", notice])
        return True

    def deliver(self, session, notice, *, cwd, flags=()):
        """One turn. ``exec resume`` keeps no options, so the launch flags are passed again."""
        self._exec(["exec", "resume", "--json"] + list(flags) + [session, notice], cwd=cwd, session=session)
        return session

    @staticmethod
    def _item(line, kinds):
        """The item in one JSON event of these types, or {}."""
        event = json.loads(line) if line.lstrip().startswith("{") else {}
        item = event.get("item") if event.get("type") in kinds else None
        return item if isinstance(item, dict) else {}

    def failure_words(self, out):
        """The newest error among the events. What Codex writes beside them says only that it read its input."""
        for line in reversed(out.splitlines()):
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("type") in ("turn.failed", "error"):
                error = event.get("error")
                words = " ".join(str((error.get("message") if isinstance(error, dict) else error) or event.get("message") or "").split())
                if words:
                    return words[:300]
        return None

    def step_words(self, line):
        return codex_step(self._item(line, ("item.started", "item.completed")))

    def step_files(self, line):
        return codex_files(self._item(line, ("item.completed",)))

    def _exec(self, argv, *, cwd, session):
        """Run one turn as a process ``stop`` can interrupt, or through a test's runner."""
        if self.run is not run_command:
            return self._call(argv, cwd=cwd, timeout=TURN_LIMIT)
        return self._run_turn([self.binary] + argv, cwd=cwd, session=session, label="codex exec")

    def attach_command(self, session):
        return [self.binary, "resume", session]

    def interactive_argv(self, session, *, cwd, flags=()):
        """A terminal on the thread that keeps the seat's limits. Approval stays ``never``, so a refused write cannot
        be allowed there."""
        kept = [flag for flag in flags if flag != "--skip-git-repo-check"]
        return [self.binary, "resume", session, "-C", str(cwd)] + kept + ["-a", "never"]


# -- Hermes ----------------------------------------------------------------------------------------

def hermes_toolless_verified(path=None):
    """Whether the owner switched Hermes on in providers.json. Anything but true is no."""
    try:
        with open(path or ROOT / "providers.json", encoding="utf-8") as handle:
            data = json.loads(handle.read())
        return (data.get("hermes") or {}).get("toolless_verified") is True
    except (OSError, ValueError, AttributeError):
        return False


class HermesCLI(RepliesPosted):
    """Hermes as a text-only seat: each call is one ``hermes chat`` process with the fixed options of ``toolless_argv``.
    Its turns run in a gateway outside the sandbox, so having no tools is what keeps it in: never add an option."""
    name = "hermes"
    BLOCKED = ("Hermes is off in TAKAMA: its turns run in the Hermes gateway, outside "
               "TAKAMA's sandbox, so a seat's access limits would not hold")
    blocked = BLOCKED
    paused_reason = "it is switched off in providers.json"
    counts_calls = True
    # What an approval card for a Hermes seat says.
    CARD_NOTE = ("Hermes is paid by use: up to " + str(costs.HERMES_CALLS_PER_TASK)
                 + " calls for this task.")

    # The fixed options of every call.
    TOOLSET = "todo"
    MAX_TURNS = "2"
    RUN_BUDGET = "90"  # seconds
    QUERIES_FLAG = "--takama-queries"
    PROCESS_TIMEOUT = 150  # seconds, start-up included

    def __init__(self, run=run_command, binary=None, *, toolless_verified=None, calls=None, switch_file=None):
        super().__init__(run, binary)
        self.toolless_verified = (hermes_toolless_verified(switch_file) if toolless_verified is None
                                  else toolless_verified is True)
        self.blocked = None if self.toolless_verified else self.BLOCKED
        self.calls = calls if calls is not None else costs.HermesCalls()

    def _refuse_unless_verified(self):
        """The switch is the gate: setting ``blocked`` to None opens nothing."""
        if not self.toolless_verified:
            raise ProviderError(self.BLOCKED)

    @classmethod
    def queries_folder(cls, flags):
        """The query folder from the seat's launch flags. Any other option is refused."""
        flags = list(flags or ())
        if len(flags) != 2 or flags[0] != cls.QUERIES_FLAG:
            raise ProviderError("a Hermes seat takes no options but its query folder; refused: "
                                + " ".join(str(f) for f in flags)[:200])
        folder = flags[1]
        if not isinstance(folder, str) or not os.path.isabs(folder) or folder.startswith("-") \
                or "\x00" in folder or os.path.normpath(folder) != folder:
            raise ProviderError("a Hermes seat's query folder must be a plain absolute path")
        return folder

    def toolless_argv(self, query_file):
        """The whole command for one call. Only ``query_file`` varies, and the finished options are checked again."""
        if not isinstance(query_file, str) or not os.path.isabs(query_file) or query_file.startswith("-") \
                or "\x00" in query_file:
            raise ProviderError("a Hermes query file must be a plain absolute path")
        if not self.binary or str(self.binary).startswith("-"):
            raise ProviderError("hermes is not installed on this Mac")
        argv = [self.binary, "chat", "--query-file", query_file, "--oneshot", "-Q", "-t", self.TOOLSET,
                "--max-turns", self.MAX_TURNS, "--run-budget", self.RUN_BUDGET]
        options = [a for a in argv[2:] if a.startswith("-")]
        if options != ["--query-file", "--oneshot", "-Q", "-t", "--max-turns", "--run-budget"] \
                or argv[argv.index("-t") + 1] != "todo":
            raise ProviderError("the Hermes command is not the tool-less one; refused")
        return argv

    def _call_once(self, text, *, flags, cwd, session, task):
        """One call, counted before its process starts. Returns its reply; the question's file is deleted after."""
        folder = self.queries_folder(flags)
        if not isinstance(text, str) or not text.strip():
            raise ProviderError("a Hermes call needs a question")
        try:
            self.calls.take(task, session)
        except costs.CapReached as exc:
            raise CallCapped(str(exc))
        query = os.path.join(folder, "q-" + uuid.uuid4().hex + ".txt")
        write_scope.write_fresh(query, text.encode("utf-8"), 0o600)
        try:
            argv = self.toolless_argv(query)
            if self.run is not run_command:
                result = self.run(argv, cwd=cwd, timeout=self.PROCESS_TIMEOUT)
                if result.code != 0:
                    raise ProviderError("hermes call failed: " + (result.err or result.out)[-300:])
            else:
                result = self._run_turn(argv, cwd=cwd, session=session, label="hermes call")
        finally:
            try:
                os.unlink(query)
            except OSError:
                pass
        return result.out or ""

    def open_desk(self, model=None):
        """Allocate an identity here. Only a message can start a paid call."""
        self._refuse_if_blocked()
        self._refuse_unless_verified()
        if model:
            raise ProviderError("a Hermes seat uses the owner's own Hermes model; TAKAMA passes none")
        return "ds-" + uuid.uuid4().hex[:16]

    def start(self, spec):
        session = self.open_desk(spec.model)
        self.replies[session] = self._call_once(spec.prompt, flags=spec.flags, cwd=spec.cwd, session=session,
                                                task=spec.task)
        return session

    def deliver(self, session, notice, *, cwd, flags=(), task=None):
        self._refuse_if_blocked()
        self._refuse_unless_verified()
        self.replies[session] = self._call_once(notice, flags=flags, cwd=cwd, session=session, task=task)
        return session

    def attach_command(self, session):
        self._refuse_if_blocked()
        raise ProviderError("a Hermes seat keeps no session to open: each call stands alone")

    def interactive_argv(self, session, *, cwd, flags=()):
        self._refuse_if_blocked()
        raise ProviderError("a Hermes seat has no terminal: it answers one call at a time")

    def readiness(self):
        """Its own setup says which service runs its model, so the page shows that one (``service``)."""
        named = []
        def provider_set(result):
            for line in result.out.splitlines():
                if line.strip().startswith("Provider:"):
                    name = line.split(":", 1)[1].strip()
                    if result.code != 0 or name.lower() in ("", "none", "not set"):
                        return False
                    named.append(name[:40])
                    return True
            return None
        ready = self._ready_from(["status"], provider_set, "Hermes has no model provider: run hermes setup in Terminal")
        return {**ready, **({"service": named[0]} if named else {})}


# -- Gemini ----------------------------------------------------------------------------------------

class AgyCLI(RepliesPosted):
    """Gemini through the Antigravity CLI: one ``agy -p`` turn per message, always inside the seat's sandbox.
    It has no TAKAMA tools: its workspace hooks bring messages in, and the host posts its final reply."""
    name = "gemini"
    SANDBOX_EXEC = "/usr/bin/sandbox-exec"
    SIGNIN = []  # it asks when it opens signed out
    UPDATE = ["update"]
    NOTICE = ("TAKAMA: new messages for you were added just before this. Act on them within your task and "
              "permissions, keep your handoff file current if something changed, and end with your answer: "
              "TAKAMA posts your final reply for you.")
    # Keeps the sign-in check from opening a browser.
    NO_BROWSER = '(version 1)(allow default)(deny process-exec (literal "/usr/bin/open"))'

    @staticmethod
    def split_flags(flags):
        """(sandbox profile, temporary folder, the rest) from ``--takama-sandbox``, ``--takama-tmp`` and other flags."""
        flags, sandbox, tmp, rest = list(flags), None, None, []
        i = 0
        while i < len(flags):
            if flags[i] in ("--takama-sandbox", "--takama-tmp") and i + 1 < len(flags):
                if flags[i] == "--takama-sandbox":
                    sandbox = flags[i + 1]
                else:
                    tmp = flags[i + 1]
                i += 2
                continue
            rest.append(flags[i])
            i += 1
        return sandbox, tmp, rest

    def _command(self, flags, args):
        sandbox, tmp, rest = self.split_flags(flags)
        if not sandbox or not tmp:
            raise ProviderError("gemini turns require the seat's sandbox")
        return ["/usr/bin/env", "TMPDIR=" + tmp, self.SANDBOX_EXEC, "-f", sandbox, self.binary] + args + rest

    @staticmethod
    def parse(out):
        """(conversation id, final reply, status) from a turn's stream-json events."""
        conversation, reply, status = None, None, None
        for line in out.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            conversation = event.get("conversation_id") or conversation
            result = event.get("result") if event.get("event") == "result" else None
            if isinstance(result, dict):
                conversation = result.get("conversation_id") or conversation
                reply, status = result.get("response"), result.get("status")
        return conversation, reply, status

    def _turn(self, flags, args, cwd, session):
        """Run one turn, keep its reply and return its conversation id. A first turn TAKAMA ended has one too."""
        argv = self._command(flags, args)
        if self.run is not run_command:
            result = self.run(argv, cwd=cwd)
            if result.code != 0:
                raise ProviderError("gemini turn failed: " + (result.err or result.out)[-300:])
        else:
            try:
                result = self._run_turn(argv, cwd=cwd, session=session or "start:" + str(cwd), label="gemini turn")
            except TurnEnded as exc:
                conversation = self.parse(exc.out)[0]
                if session or not conversation:
                    raise
                return conversation
        conversation, reply, status = self.parse(result.out)
        if not conversation:
            raise ProviderError("agy did not report a conversation id")
        if status not in (None, "SUCCESS"):
            raise ProviderError("agy turn ended " + str(status) + ": " + (reply or result.err or "")[-200:])
        self.replies[conversation] = reply or ""
        return conversation

    def start(self, spec):
        args = ["-p", spec.prompt, "--output-format", "stream-json", "--mode", "accept-edits"]
        if spec.model:
            args += ["--model", spec.model]
        return self._turn(spec.flags, args, spec.cwd, None)

    def deliver(self, session, notice, *, cwd, flags=()):
        self._turn(flags, ["-p", self.NOTICE, "--output-format", "stream-json", "--mode", "accept-edits",
                           "--conversation", session], cwd, session)
        return session

    def readiness(self):
        def listed(result):
            text = (result.out + result.err).lower()
            if "sign in" in text or "log in" in text or "login" in text or "oauth" in text:
                return False
            return result.code == 0 and "gemini" in text
        try:
            result = self.run([self.SANDBOX_EXEC, "-p", self.NO_BROWSER, self.binary, "models"],
                              timeout=self.READY_TIMEOUT)
        except (OSError, subprocess.SubprocessError) as exc:
            return {"signed_in": None, "detail": "agy models did not answer: " + type(exc).__name__}
        ok = listed(result)
        return {"signed_in": ok, "detail": None if ok else "Gemini is signed out: run agy in Terminal and sign in"}

    def attach_command(self, session):
        return [self.binary, "--conversation", session]

    def interactive_argv(self, session, *, cwd, flags=()):
        """agy's own terminal on the seat's conversation, inside the same sandbox."""
        return self._command(flags, ["--conversation", session])


ADAPTERS = {"claude": ClaudeCLI, "codex": CodexCLI, "hermes": HermesCLI, "gemini": AgyCLI}
