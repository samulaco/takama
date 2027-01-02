"""How full the owner's plans are, read before a limit hits.

Each brand's own program answers for the whole account, without a model call: Codex in ``codex_limits``, Claude in
``ClaudeCLI.plan_limits``. Between two answers, each Claude seat's status line runs ``python usage.py <file>``, which keeps the
reading of its last reply outside every grant and prints nothing.
The host then pauses its own continues, raises a card and times a cooldown. Without a reading
nothing changes.
"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

FILE = "usage.json"
SLOW_AT = 80.0  # percent, weekly: a card for the owner
HOLD_AT = 95.0  # percent, either window: own turns wait
LIMIT_AT = 99.0  # percent; a cooldown waits for this window
STALE_AFTER = 8 * 3600  # seconds
ASK_EVERY = 180  # seconds
ASK_UNUSED = 14 * 60  # seconds, for a brand nobody here runs on now
ASK_LOOKING = 20  # seconds, when the owner opens the Usage window
TOLD_FOR = 15 * 60  # seconds a brand's own answer counts
WINDOWS = (("five_hour", "5-hour"), ("seven_day", "weekly"))
WINDOW_FILE = "context-window.json"


# -- a seat's status line --------------------------------------------------------------------------

def statusline(python, usage_file):
    """The status line setting for a Claude seat."""
    from agents import grants
    return {"type": "command",
            "command": grants._quote(python) + " " + grants._quote(str(Path(__file__).resolve()))
            + " " + grants._quote(str(usage_file))}


def _session_tag(session):
    """A fingerprint of a session, whose id is never stored. Eight characters: some commands give no more."""
    return hashlib.sha256(session[:8].encode()).hexdigest()


def _is_window(size):
    """Whether this can be a context window, in tokens."""
    return type(size) is int and 1_000 <= size <= 10_000_000


def _write(path, reading):
    temp = path.with_name(path.name + ".tmp")
    try:
        temp.write_text(json.dumps(reading), encoding="utf-8")
        os.replace(temp, path)
    except OSError:
        return None
    return reading


def record(raw, path, *, now=None):
    """Write a status line's rate limits to ``path``, or None when it has none. The window size is kept either way."""
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    now = time.time() if now is None else now
    session, context, limits = data.get("session_id"), data.get("context_window"), data.get("rate_limits")
    size = context.get("context_window_size") if isinstance(context, dict) else None
    if isinstance(session, str) and len(session) >= 8 and _is_window(size):
        _write(Path(path).with_name(WINDOW_FILE), {"at": now, "tag": _session_tag(session), "size": size})
    if not isinstance(limits, dict):
        return None
    reading = {"at": now}
    for key, _ in WINDOWS:
        window = limits.get(key)
        if isinstance(window, dict) and isinstance(window.get("used_percentage"), (int, float)):
            reading[key] = {"used": float(window["used_percentage"]),
                            "resets_at": window.get("resets_at") if isinstance(window.get("resets_at"), (int, float))
                            else None}
    if len(reading) == 1:
        return None
    return _write(Path(path), reading)


# -- asking a brand --------------------------------------------------------------------------------

def _unix(text):
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return None


def _percent(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def claude_reading(answer, now):
    """The windows in Claude's own answer about usage, with the weekly limits of single models in ``models``; None when it names none."""
    limits = (answer if isinstance(answer, dict) else {}).get("rate_limits")
    limits = limits if isinstance(limits, dict) else {}
    reading = {"at": now}
    for key, _ in WINDOWS:
        window = limits.get(key)
        if isinstance(window, dict) and _percent(window.get("utilization")):
            reading[key] = {"used": float(window["utilization"]), "resets_at": _unix(window.get("resets_at"))}
    if len(reading) == 1:
        return None  # an API key has no plan
    models = []
    for limit in limits.get("limits") or []:
        scope = limit.get("scope") if isinstance(limit, dict) else None
        name = ((scope or {}).get("model") or {}).get("display_name")
        if limit.get("group") == "weekly" and isinstance(name, str) and _percent(limit.get("percent")):
            models.append({"name": name[:40], "used": float(limit["percent"]), "resets_at": _unix(limit.get("resets_at"))})
    return {**reading, **({"models": models} if models else {})}


MINUTES = {300: "five_hour", 10080: "seven_day"}


def codex_reading(answer, now):
    """The windows in an ``account/rateLimits/read`` answer, told apart by length; None when it names none."""
    answer = answer if isinstance(answer, dict) else {}
    limits = (answer.get("rateLimitsByLimitId") or {}).get("codex") or answer.get("rateLimits") or {}
    reading = {"at": now}
    for window in (limits.get("primary"), limits.get("secondary")):
        key = MINUTES.get(window.get("windowDurationMins")) if isinstance(window, dict) else None
        used = window.get("usedPercent") if key else None
        if key and isinstance(used, (int, float)) and not isinstance(used, bool):
            resets = window.get("resetsAt")
            reading[key] = {"used": float(used), "resets_at": resets if isinstance(resets, (int, float)) else None}
    return reading if len(reading) > 1 else None


def codex_limits(binary, *, timeout=20):
    """Ask Codex's own program how full the plan is. It starts no conversation and no model. Raises on failure."""
    env = {k: os.environ[k] for k in ("HOME", "PATH", "USER", "LANG") if k in os.environ}
    proc = subprocess.Popen([binary, "app-server"], cwd=tempfile.gettempdir(), env=env, text=True,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    stop = threading.Timer(timeout, proc.kill)
    stop.start()
    try:
        def say(message):
            proc.stdin.write(json.dumps(message) + "\n")
            proc.stdin.flush()
        say({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "local-client", "version": "1"}}})
        for line in proc.stdout:
            message = json.loads(line)
            if message.get("id") == 1 and "result" in message:
                say({"method": "initialized"})
                say({"id": 2, "method": "account/rateLimits/read", "params": {"excludeResetCreditDetails": True}})
            elif message.get("id") == 2 and "result" in message:
                return message["result"]
            elif message.get("id") in (1, 2):
                break
        raise OSError("Codex did not say how full the plan is")
    finally:
        try:
            proc.stdin.close()
            proc.wait(3)
        except (OSError, subprocess.TimeoutExpired):
            proc.kill()
            proc.wait()
        stop.cancel()
        proc.stdout.close()


# -- the newest reading ----------------------------------------------------------------------------

def _clock(timestamp):
    when = datetime.fromtimestamp(timestamp)
    return when.strftime("%H:%M") if when.date() == datetime.now().date() else when.strftime("%a %H:%M")


class Usage:
    """The newest plan reading per brand."""

    def __init__(self, host, *, clock=time.time):
        self.host = host
        self.clock = clock
        self.told, self._asked, self._asking = {}, {}, set()  # by brand

    def ask(self, providers, *, every=ASK_EVERY, wait=False):
        """Ask each brand here that can say how full its plan is, at most once in ``every`` seconds, off the host's loop."""
        for provider in providers:
            how = getattr((getattr(self.host, "adapters", None) or {}).get(provider), "plan_limits", None)
            if how is None or provider in self._asking or self.clock() - self._asked.get(provider, 0) < every:
                continue
            self._asked[provider] = self.clock()
            self._asking.add(provider)
            thread = threading.Thread(target=self._hear, args=(provider, how), name="takama-plan", daemon=True)
            thread.start()
            if wait:
                thread.join()

    def unheard(self):
        """Whether a brand is being asked and has never answered: until then nothing new should start on a guess."""
        return any(p not in self.told for p in list(self._asking))

    def _hear(self, provider, how):
        try:
            reading = how(self.clock())
            if reading:
                self.told[provider] = reading
        except Exception as exc:
            print("Plan use of " + provider + ": " + type(exc).__name__, flush=True)
        finally:
            self._asking.discard(provider)

    def _file(self, agent_id):
        root = getattr(self.host, "state_root", None)
        return Path(root) / "agents" / agent_id / FILE if root else None

    def context_window(self, agent, now=None):
        session = agent.get("session")
        if agent.get("provider") != "claude" or not isinstance(session, str) or len(session) < 8:
            return None
        path = self._file(agent["id"])
        if not path:
            return None
        try:
            entry = json.loads(path.with_name(WINDOW_FILE).read_text(encoding="utf-8"))
            age = (self.clock() if now is None else now) - entry["at"]
            size = entry["size"]
            if 0 <= age <= STALE_AFTER and entry["tag"] == _session_tag(session) and _is_window(size):
                return size
        except (OSError, ValueError, TypeError, KeyError):
            pass
        return None

    def latest(self, provider="claude", now=None):
        """What is known of this brand's plan now, without windows already past their reset; or None. The brand's own answer
        counts, and a seat's newer reading adds to it where it shows more use."""
        now = self.clock() if now is None else now
        told = self.told.get(provider)
        if told is not None and now - told["at"] > TOLD_FOR:
            told = None
        best = told
        for agent in list(self.host.studio.agents().values()):
            if agent.get("provider") != provider:
                continue
            path = self._file(agent["id"])
            try:
                reading = json.loads(path.read_text(encoding="utf-8")) if path and path.is_file() else None
            except (OSError, ValueError):
                reading = None
            if not isinstance(reading, dict) or now - (reading.get("at") or 0) > STALE_AFTER:
                continue
            if best is None or reading["at"] > best["at"]:
                best = reading
        if best is None:
            return None
        def open_(window):
            return isinstance(window, dict) and not (window.get("resets_at") and window["resets_at"] <= now)
        windows = {}
        for key, _ in WINDOWS:
            found = [r[key] for r in ([told, best] if told not in (None, best) else [best]) if open_(r.get(key))]
            if found:
                # in one window use only grows; a later reset is a newer window
                windows[key] = max(found, key=lambda w: (round((w.get("resets_at") or 0) / 60), w["used"]))
        models = [m for m in (told or {}).get("models") or [] if open_(m)]
        return {"at": best["at"], **windows, **({"models": models} if models else {})} if windows else None

    def report(self, providers, now=None):
        """A fresh reading per brand for the owner. None means not reported, never zero use."""
        now = self.clock() if now is None else now
        return {provider: self.latest(provider, now) for provider in providers}

    def hold(self, provider="claude", now=None):
        """Why TAKAMA should not start a turn of its own on this brand now, or None."""
        reading = self.latest(provider, now)
        for key, label in WINDOWS:
            window = (reading or {}).get(key)
            if window and window["used"] >= HOLD_AT:
                return ("the " + provider.capitalize() + " plan's " + label + " limit is " + str(int(window["used"])) + "% used"
                        + (" until " + _clock(window["resets_at"]) if window.get("resets_at") else ""))
        return None

    def weekly(self, provider="claude", now=None):
        return (self.latest(provider, now) or {}).get("seven_day")

    def reset_hint(self, agent, now=None):
        """Seconds until the full window resets, for a seat that just hit its limit; None when unknown."""
        now = self.clock() if now is None else now
        reading = self.latest(agent.get("provider"), now)
        full = [w["resets_at"] for key, _ in WINDOWS for w in [(reading or {}).get(key)]
                if w and w["used"] >= LIMIT_AT and w.get("resets_at")]
        return max(full) - now + 60 if full else None


# -- run as a status line --------------------------------------------------------------------------

if __name__ == "__main__":
    if len(sys.argv) == 2:
        try:
            record(sys.stdin.read(), sys.argv[1])
        except Exception:
            pass
