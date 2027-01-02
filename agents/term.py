"""Host-owned terminals: one running program per agent, which browser tabs only view.

The host owns the process, since closing a ``codex resume`` view would end its turn.
Output is kept with absolute offsets for viewers that reconnect, and one viewer at a time may type.
Stopping ends every descendant, also those in other process groups.
``Terminal.asks`` says what it waits for when a program in it needs the owner's choice.
"""
from __future__ import annotations

import base64
import fcntl
import os
import pty
import select
import signal
import struct
import subprocess
import termios
import threading
import time

from agents import screen

READ_CHUNK = 16384
HISTORY_BYTES = 512 * 1024  # bytes per agent
MAX_INPUT = 64 * 1024  # bytes in one message
COLS_RANGE = (20, 400)
ROWS_RANGE = (5, 200)
INITIAL_COLS, INITIAL_ROWS = 120, 32
WRITE_STALL = 5.0  # seconds
WAIT_MAX = 20.0  # seconds
ASK_SETTLE = 1.0  # seconds a question must stay on the screen before it counts
ENV_ALLOW = ("HOME", "PATH", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "SHELL", "TMPDIR")


class TermError(Exception):
    """A terminal request the host refuses: a bad size, no lease or a stale sequence."""


def child_env(extra=None):
    """Only what an interactive program needs. The host's tokens and settings never pass through."""
    env = {k: os.environ[k] for k in ENV_ALLOW if k in os.environ}
    env.update({"TERM": "xterm-256color", "COLORTERM": "truecolor", "TERM_PROGRAM": "TAKAMA"})
    env.update({str(k): str(v) for k, v in (extra or {}).items()})
    return env


def descendants(pid, ps_output=None):
    """Every process descended from ``pid``, even in other process groups."""
    if ps_output is None:
        try:
            ps_output = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True,
                                       timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return []
    children = {}
    for line in ps_output.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            children.setdefault(int(parts[1]), []).append(int(parts[0]))
    found, stack = [], [pid]
    while stack:
        for child in children.get(stack.pop(), []):
            if child not in found:
                found.append(child)
                stack.append(child)
    return found


# -- one program -----------------------------------------------------------------------------------

class PtyProcess:
    """One pty and the process tree attached to it."""

    def __init__(self, argv, cwd, on_output, on_exit=None, env=None, cols=INITIAL_COLS, rows=INITIAL_ROWS):
        if os.name != "posix":
            raise NotImplementedError("PtyProcess requires POSIX")
        argv = [str(part) for part in argv]
        if not argv or not os.path.isabs(argv[0]):
            raise ValueError("argv[0] must be an absolute path")
        self._on_output, self._on_exit = on_output, on_exit
        self._lock = threading.Lock()
        self._closed = False
        self._reported = False
        master, slave = pty.openpty()
        try:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
            self._proc = subprocess.Popen(argv, cwd=str(cwd), env=child_env(env), stdin=slave, stdout=slave,
                                          stderr=slave, start_new_session=True, close_fds=True)
        except Exception:
            os.close(master)
            raise
        finally:
            os.close(slave)
        os.set_blocking(master, False)
        self._master = master
        self.pid = self._proc.pid
        self._pgid = self.pid
        threading.Thread(target=self._read_loop, daemon=True, name="takama-pty-" + str(self.pid)).start()
        threading.Thread(target=self._wait_exit, daemon=True, name="takama-pty-wait-" + str(self.pid)).start()

    def _read_loop(self):
        """Pass output on until the program ends. The pty never blocks, so a stuck write cannot hold this up."""
        while True:
            with self._lock:
                if self._closed:
                    return
                fd = self._master
            try:
                if not select.select([fd], [], [], 0.5)[0]:
                    continue
                data = os.read(fd, READ_CHUNK)
            except BlockingIOError:
                continue
            except (OSError, ValueError):
                return
            if not data:
                return
            try:
                self._on_output(data)
            except Exception:
                pass

    def _wait_exit(self):
        self._proc.wait()
        self._finish("exited")

    def _finish(self, outcome):
        with self._lock:
            if self._reported:
                return
            self._reported = True
            self._closed = True
            fd = self._master
        try:
            os.close(fd)
        except OSError:
            pass
        if self._on_exit:
            try:
                self._on_exit(outcome, self._proc.returncode)
            except Exception:
                pass

    def alive(self):
        return self._proc.poll() is None

    def write(self, data):
        with self._lock:
            if self._closed:
                raise TermError("the terminal has ended")
            fd = self._master
        view = memoryview(data)
        deadline = time.monotonic() + WRITE_STALL
        while view:
            if not select.select([], [fd], [], max(0.0, deadline - time.monotonic()))[1]:
                raise TermError("the program is not accepting input right now; try again")
            try:
                written = os.write(fd, view[:4096])
            except BlockingIOError:
                continue
            except OSError as exc:
                raise TermError("the terminal has ended") from exc
            view = view[written:]
            deadline = time.monotonic() + WRITE_STALL

    def resize(self, cols, rows):
        with self._lock:
            if self._closed:
                return
            fd = self._master
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        try:
            os.killpg(self._pgid, signal.SIGWINCH)
        except (ProcessLookupError, PermissionError):
            pass

    def stop(self, timeout=2.0):
        """End the process group and every descendant. True once nothing it started is left running."""
        tree = [self.pid] + descendants(self.pid)
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(self._pgid, sig)
            except (ProcessLookupError, PermissionError):
                pass
            for pid in tree:
                try:
                    os.kill(pid, sig)
                except (ProcessLookupError, PermissionError):
                    pass
            deadline = time.monotonic() + timeout / 2
            while time.monotonic() < deadline:
                self._proc.poll()
                if not any(_pid_alive(pid) for pid in tree):
                    self._finish("stopped")
                    return True
                time.sleep(0.05)
        self._proc.poll()
        gone = not any(_pid_alive(pid) for pid in tree)
        if gone:
            self._finish("stopped")
        return gone


def _pid_alive(pid):
    """Whether a process runs. An ended child still answers, so it is collected here."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        done, _ = os.waitpid(pid, os.WNOHANG)
        if done == pid:
            return False
    except ChildProcessError:
        pass
    return True


# -- one agent's terminal --------------------------------------------------------------------------

class Terminal:
    """One agent's program, its output history and the lease of the viewer that types."""

    def __init__(self, agent_id, generation, spawn):
        self.agent_id = agent_id
        self.generation = generation  # the agent's, when opened
        self.epoch = int(time.time() * 1000)  # new with each process
        self._cond = threading.Condition()
        self._input = threading.Lock()
        self._history = bytearray()
        self._start = 0  # offset of _history[0]
        self._end = 0  # offset after the last byte
        self.lease = None  # the viewer that may type
        self.seq = 0  # the last input taken from it
        self.exit = None
        self.size = (INITIAL_COLS, INITIAL_ROWS)
        self._view = threading.Lock()  # guards the five below
        self._screen = screen.Screen(INITIAL_COLS, INITIAL_ROWS)
        self._drawn = False  # something came since the screen was last read
        self._drawn_at = 0.0  # when, by time.time()
        self._asked = None  # the question on the screen
        self._asked_at = 0.0  # since when, by time.time()
        self.proc = spawn(self._output, self._exited)

    def _output(self, data):
        with self._cond:
            self._history += data
            self._end += len(data)
            overflow = len(self._history) - HISTORY_BYTES
            if overflow > 0:
                del self._history[:overflow]
                self._start += overflow
            self._cond.notify_all()
        with self._view:
            self._screen.feed(data)
            self._drawn, self._drawn_at = True, time.time()

    def _exited(self, outcome, code):
        with self._cond:
            self.exit = {"outcome": outcome, "code": code}
            self._cond.notify_all()

    def alive(self):
        return self.exit is None and self.proc.alive()

    def asks(self):
        """{"title", "options", "at"} while the program waits for the owner's choice, else None. ``at`` is since when, by
        time.time(). It is read from the screen, and counts once it has stayed there for ``ASK_SETTLE``."""
        with self._view:
            if self._drawn:
                self._drawn = False
                asked = screen.question(self._screen.lines())
                if asked != self._asked:
                    self._asked, self._asked_at = asked, self._drawn_at
            if self._asked is None or time.time() - self._asked_at < ASK_SETTLE:
                return None
            return {**self._asked, "at": self._asked_at}

    def read(self, offset, epoch=None, wait=WAIT_MAX):
        """Output after ``offset``, waiting up to ``wait`` seconds. ``resync``: the viewer must clear its screen."""
        deadline = time.monotonic() + max(0.0, min(wait, WAIT_MAX))
        with self._cond:
            stale_epoch = epoch is not None and epoch != self.epoch
            while not stale_epoch and offset >= self._end and self.exit is None:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                self._cond.wait(left)
            resync = stale_epoch or offset < self._start or offset > self._end
            begin = self._start if resync else offset
            chunk = bytes(self._history[begin - self._start:])
            return {"epoch": self.epoch, "start": begin, "end": self._end, "resync": resync,
                    "data": base64.b64encode(chunk).decode("ascii"), "exit": self.exit,
                    "lease": self.lease}

    def take_lease(self, viewer):
        with self._cond:
            if self.lease != viewer:
                self.lease, self.seq = viewer, 0
            return self.seq

    def release(self, viewer):
        with self._cond:
            if self.lease == viewer:
                self.lease, self.seq = None, 0

    def write(self, viewer, seq, data):
        """Input from the lease holder, in order: a repeated ``seq`` is not typed twice, a gap is refused.
        It has its own lock, never ``_cond``: a program slow to read must not stop viewers reading its output."""
        if len(data) > MAX_INPUT:
            raise TermError("input too large (limit " + str(MAX_INPUT) + " bytes)")
        with self._input:
            with self._cond:
                if self.lease != viewer:
                    raise TermError("another view is typing in this terminal")
                if seq <= self.seq:
                    return self.seq
                if seq != self.seq + 1:
                    raise TermError("input out of order: expected " + str(self.seq + 1))
            self.proc.write(data)
            with self._cond:
                if self.lease == viewer:
                    self.seq = seq
                return seq

    def resize(self, cols, rows):
        if not (COLS_RANGE[0] <= cols <= COLS_RANGE[1] and ROWS_RANGE[0] <= rows <= ROWS_RANGE[1]):
            raise TermError("terminal size out of range")
        self.size = (cols, rows)
        with self._view:
            self._screen.resize(cols, rows)
        self.proc.resize(cols, rows)

    def redraw(self):
        """Make the program repaint its whole screen by a nudge of its size, for a viewer that reconnects."""
        cols, rows = self.size
        self.proc.resize(max(COLS_RANGE[0], cols - 1), rows)
        time.sleep(0.05)
        self.proc.resize(cols, rows)


# -- every agent's terminal ------------------------------------------------------------------------

class Terminals:
    """At most one running program per agent. Opening again gives the same one."""

    def __init__(self, spawner=None):
        self._lock = threading.Lock()
        self._by_agent = {}
        self._spawner = spawner or (lambda argv, cwd, env, on_out, on_exit:
                                    PtyProcess(argv, cwd, on_out, on_exit, env=env))

    def get(self, agent_id):
        with self._lock:
            term = self._by_agent.get(agent_id)
            return term if term is not None and term.alive() else None

    def open(self, agent_id, argv, cwd, env=None, generation=0):
        """(terminal, created)."""
        with self._lock:
            term = self._by_agent.get(agent_id)
            if term is not None and term.alive():
                return term, False
            term = Terminal(agent_id, generation,
                            lambda on_out, on_exit: self._spawner(argv, cwd, env, on_out, on_exit))
            self._by_agent[agent_id] = term
            return term, True

    def stop(self, agent_id):
        """End this agent's program. True when nothing is left running."""
        with self._lock:
            term = self._by_agent.pop(agent_id, None)
        if term is None:
            return True
        return term.proc.stop()

    def live(self):
        with self._lock:
            return {agent: term for agent, term in self._by_agent.items() if term.alive()}
