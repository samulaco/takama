"""Screenshots for agents: a page on this Mac or in the vault, taken with headless Chrome.

Only http(s) on loopback, never TAKAMA's own ports. PROXY is a dead port: every request or redirect off loopback fails.
A vault page goes through ``VaultServer``, never file://, so it reaches only files the agent may read.
Every run has a fresh profile, no shell, a timeout and an hourly limit.
"""
from __future__ import annotations

import http.server
import mimetypes
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

LOOPBACK = ("127.0.0.1", "localhost", "::1")
ALWAYS_REFUSED = frozenset({7387, 7388, 4302})   # host, viewer and bus
OWN_PORTS = set()                                # the host adds its configured ports
SIZES = {"desktop": (1440, 900), "phone": (390, 844)}
FULL_PAGE_HEIGHT = {"desktop": 4000, "phone": 3000}   # window height in pixels
WAIT_DEFAULT, WAIT_MAX = 1500, 8000
LIMIT_PER_HOUR, HOUR = 30, 3600
TIMEOUT = 30
SMOOTH = ("--disable-gpu", "--disable-gpu-vsync", "--disable-frame-rate-limit")  # animations keep up with the simulated time
SMOOTH_TIMEOUT = 8  # a page that uses WebGL can hang under SMOOTH
PROXY = "--proxy-server=http://127.0.0.1:9"
CHROME_APP = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PROFILE = "takama-shot-"  # each run's temp folder starts with this
PAGES = (".html", ".htm", ".svg")
STILLS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".tiff", ".tif", ".bmp")


class CaptureError(Exception):
    """A refusal or failure, worded for the agent."""


def check_url(url, refused=()):
    """The URL if it is plain http(s) on loopback and not on one of TAKAMA's ports, else CaptureError."""
    if not isinstance(url, str) or not url or len(url) > 2000 or re.search(r"[\s\x00-\x1f]", url):
        raise CaptureError("Give one http://127.0.0.1:PORT/ or http://localhost:PORT/ address")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise CaptureError("That address is not valid") from exc
    if parts.scheme not in ("http", "https"):
        raise CaptureError("Only http or https addresses on this Mac (127.0.0.1, localhost or [::1])")
    if parts.username is not None or parts.password is not None:
        raise CaptureError("Leave the name and password out of the address")
    if (parts.hostname or "").lower() not in LOOPBACK:
        raise CaptureError("Only pages on this Mac (127.0.0.1, localhost or [::1]) can be looked at")
    port = port or (443 if parts.scheme == "https" else 80)
    if port in ALWAYS_REFUSED or port in OWN_PORTS or port in refused:
        raise CaptureError("That port belongs to TAKAMA itself and can't be looked at")
    return url


def check_options(args):
    """(size name, wait ms, full page) from the arguments, or CaptureError."""
    size = args.get("size", "desktop")
    if size not in SIZES:
        raise CaptureError("size is desktop or phone")
    wait = args.get("wait_ms", WAIT_DEFAULT)
    if type(wait) is not int or not 0 <= wait <= WAIT_MAX:
        raise CaptureError("wait_ms is a whole number from 0 to " + str(WAIT_MAX))
    full = args.get("full_page", False)
    if not isinstance(full, bool):
        raise CaptureError("full_page is true or false")
    return size, wait, full


def find_chrome(home=None):
    """Playwright's headless shell (newest first), else Google Chrome, else None.
    The shell is a program of its own, so the owner's Chrome and its Dock icon are left alone."""
    cache = Path(home or Path.home()) / "Library" / "Caches" / "ms-playwright"
    shells = sorted(cache.glob("chromium_headless_shell-*/*/chrome-headless-shell"), reverse=True,
                    key=lambda shell: int(re.sub(r"\D", "", shell.parts[-3]) or 0))
    for shell in shells:
        if os.access(shell, os.X_OK):
            return str(shell)
    return CHROME_APP if os.access(CHROME_APP, os.X_OK) else None


def leftovers(listing):
    """The browsers in a ``ps`` listing (pid, parent, command) that took a screenshot for a TAKAMA that has since gone."""
    found = []
    for line in listing.splitlines():
        parts = line.split(None, 2)
        if (len(parts) == 3 and parts[0].isdigit() and parts[1] == "1" and " --screenshot=" in parts[2]
                and re.search(r" --user-data-dir=\S*/" + PROFILE, parts[2])):
            found.append(int(parts[0]))
    return found


def close_leftovers():
    """Close them. Each one leads its own process group, so its helpers go with it."""
    try:
        listing = subprocess.run(["/bin/ps", "-axww", "-o", "pid=,ppid=,command="], stdin=subprocess.DEVNULL,
                                 capture_output=True, timeout=5).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return
    for pid in leftovers(listing):
        try:
            os.killpg(pid, signal.SIGKILL)
        except OSError:
            pass


def build_argv(chrome, profile, out, url, size, wait_ms, full_page, only=None, smooth=True):
    """The whole command as a list. Never joined into a shell string. ``only``: the one local port the page may load from."""
    width, height = SIZES[size]
    if full_page:
        height = FULL_PAGE_HEIGHT[size]
    return [chrome, "--headless=new", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
            "--disable-sync", "--use-mock-keychain", "--password-store=basic", "--hide-scrollbars", "--mute-audio",
            "--disable-background-networking", "--deny-permission-prompts",
            "--user-data-dir=" + str(profile),
            *([PROXY] if only is None else ["--proxy-server=http://127.0.0.1:" + str(only), "--proxy-bypass-list=<-loopback>"]),
            "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE localhost , EXCLUDE 127.0.0.1",
            *(SMOOTH if smooth else ()),
            "--window-size=%d,%d" % (width, height), "--virtual-time-budget=" + str(max(1, wait_ms)),  # 0 never ends
            "--screenshot=" + str(out), url]


def run_process(argv, timeout=TIMEOUT):
    """Run argv with no shell; on timeout kill the whole process group. Returns (exit code, last stderr)."""
    close_leftovers()
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                               start_new_session=True)
    try:
        _, err = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            process.kill()
        process.communicate()
        raise CaptureError("The page took longer than " + str(timeout) + " seconds, so the screenshot was stopped")
    return process.returncode, (err or b"").decode("utf-8", "replace")[-300:]


def shoot(url, size, wait_ms, full_page, out, runner=run_process, chrome=None, only=None):
    """Screenshot ``url`` into the PNG file ``out``, a second time without ``SMOOTH`` if the first one hangs.
    The profile's temp folder is always deleted."""
    chrome = chrome or find_chrome()
    if not chrome:
        raise CaptureError("No Chrome found on this Mac, so nothing can be looked at")
    for smooth, seconds in ((True, SMOOTH_TIMEOUT), (False, TIMEOUT)):
        profile = tempfile.mkdtemp(prefix=PROFILE)
        try:
            code, err = runner(build_argv(chrome, profile, out, url, size, wait_ms, full_page, only, smooth), seconds)
            break
        except CaptureError:
            if not smooth:
                raise
        finally:
            shutil.rmtree(profile, ignore_errors=True)
    if not Path(out).is_file() or Path(out).stat().st_size == 0:
        raise CaptureError("Chrome could not take the picture (exit " + str(code) + ")")
    return Path(out)


class Limiter:
    """At most ``limit`` screenshots per agent in any rolling hour."""

    def __init__(self, limit=LIMIT_PER_HOUR, clock=time.time):
        self.limit, self.clock, self.lock, self.seen = limit, clock, threading.Lock(), defaultdict(deque)

    def take(self, agent):
        with self.lock:
            now, times = self.clock(), self.seen[agent]
            while times and now - times[0] >= HOUR:
                times.popleft()
            if len(times) >= self.limit:
                wait = int((HOUR - (now - times[0])) // 60) + 1
                raise CaptureError("You've used your %d screenshots for this hour. The next one is free in about %d minutes"
                                   % (self.limit, wait))
            times.append(now)


LIMITER = Limiter()


def slug(text, size=40):
    text = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return text[:size].strip("-") or "page"


def stamp(now=None):
    return time.strftime("%Y-%m-%d %H%M", time.localtime(now))


def name_for(target, now=None):
    """``YYYY-MM-DD HHMM slug.png``, from the file's name or the page's host and path."""
    if "://" in target:
        parts = urlsplit(target)
        label = (parts.hostname or "") + "-" + str(parts.port or "") + parts.path
    else:
        label = Path(target).stem
    return stamp(now) + " " + slug(label) + ".png"


class VaultServer:
    """A loopback server for one screenshot. It serves only files ``allowed(rel)`` lets through (the agent's read scope),
    found with ``resolve(rel)``; anything else is a 404, also an address elsewhere when it serves as Chrome's proxy."""

    def __init__(self, allowed, resolve):
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                asked = urlsplit(self.path)
                rel = unquote(asked.path).lstrip("/")
                try:
                    here = asked.netloc in ("", "127.0.0.1:" + str(outer.port))
                    full = resolve(rel) if here and allowed(rel) else None
                    body = full.read_bytes() if full is not None and full.stat().st_size <= 64 * 1024 * 1024 else None
                except Exception:
                    body = None
                if body is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                kind = mimetypes.guess_type(full.name)[0] or "application/octet-stream"
                self.send_response(200)
                self.send_header("Content-Type", kind + ("; charset=utf-8" if kind.startswith("text/") else ""))
                self.send_header("Content-Length", str(len(body)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()

    def url(self, rel):
        return "http://127.0.0.1:" + str(self.port) + "/" + quote(rel)
