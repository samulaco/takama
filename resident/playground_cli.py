"""The Playground's two command lines: Hermes on the paid service in the settings (``hermes_service.py``), Codex on its ChatGPT
subscription."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from agents import hermes_service
from agents import providers
from agents.hermes_box import HERMES

MODEL = "gpt-5.6-luna"
STATUS = """
import sys
from hermes_cli.auth import get_api_key_provider_status
s = get_api_key_provider_status(sys.argv[1])
url = s.get('base_url') or ''
ok = s.get('logged_in') is True and url.startswith('https://')
raise SystemExit(0 if ok else 1)
"""
BALANCE = """
import json, sys, urllib.request
from hermes_cli.auth import resolve_api_key_provider_credentials
c = resolve_api_key_provider_credentials(sys.argv[1])
key = c.get("api_key") or ""
if not key:
    raise SystemExit(0)
req = urllib.request.Request(sys.argv[2], headers={"Authorization": "Bearer " + key})
try:
    with urllib.request.urlopen(req, timeout=8) as r:
        data = json.load(r)
except Exception:
    raise SystemExit(0)
infos = data.get("balance_infos") or []
if infos and isinstance(infos[0], dict):
    i = infos[0]
    print(json.dumps({"currency": str(i.get("currency") or "USD"), "total": float(i.get("total_balance") or 0),
                      "granted": float(i.get("granted_balance") or 0), "topped_up": float(i.get("topped_up_balance") or 0),
                      "available": bool(data.get("is_available"))}))
"""


def environment():
    return {k: os.environ[k] for k in ("PATH", "HOME", "USER", "LANG", "TMPDIR") if k in os.environ}


def idle():
    """Whether nobody has touched this Mac for ten minutes. Unknown is never idle."""
    try:
        result = subprocess.run(["/usr/sbin/ioreg", "-c", "IOHIDSystem", "-r", "-d", "1"],
                                capture_output=True, timeout=3, env=environment())
        readings = re.findall(rb'"HIDIdleTime"\s*=\s*(\d+)', result.stdout)
        return not result.returncode and bool(readings) and min(map(int, readings)) >= 600 * 10**9
    except (OSError, subprocess.SubprocessError):
        return False


def codex_binary():
    return shutil.which("codex") or "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"


def check(seat):
    """Why an explorer can't run now, or None. ``STATUS`` runs in Hermes's own environment, so no key leaves it."""
    env = environment()
    try:
        if seat == "hermes":
            wrong = hermes_service.problem()
            if wrong:
                return wrong
            service = hermes_service.service()
            profile = HERMES / "profiles" / service.profile
            if profile.resolve() != profile or not (profile / "config.yaml").is_file():
                return "Missing Hermes profile " + service.profile
            if not providers.hermes_toolless_verified() or not (Path.home() / ".local/bin/hermes").is_file():
                return "Hermes text-only access is unavailable"
            install = HERMES / "hermes-agent"
            result = subprocess.run([str(install / "venv/bin/python"), "-B", "-c", STATUS, service.provider],
                                    cwd=install, env={**env, "HERMES_HOME": str(profile)},
                                    capture_output=True, timeout=8)
            return None if result.returncode == 0 else service.sign_in
        if seat != "codex" or not Path("/usr/bin/sandbox-exec").is_file():
            return "Local Codex sandbox unavailable"
        result = subprocess.run([codex_binary(), "login", "status"], env=env, cwd="/private/tmp",
                                capture_output=True, timeout=8)
        if result.returncode or b"Logged in using ChatGPT" not in result.stderr + result.stdout:
            return "Sign in to Codex with ChatGPT"
    except (OSError, subprocess.SubprocessError):
        return "Could not verify the subscription CLI"
    return None


def balance():
    """What is left on the profile's key, or None when the settings name no address that says it. ``BALANCE`` runs in Hermes's
    own environment, so the key never leaves it."""
    if hermes_service.problem() or not hermes_service.service().balance:
        return None
    env, service = environment(), hermes_service.service()
    profile = HERMES / "profiles" / service.profile
    install = HERMES / "hermes-agent"
    try:
        result = subprocess.run([str(install / "venv/bin/python"), "-B", "-c", BALANCE, service.provider, service.balance],
                                cwd=install, env={**env, "HERMES_HOME": str(profile)},
                                capture_output=True, timeout=10, text=True)
        if result.returncode or not result.stdout.strip():
            return None
        data = json.loads(result.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("currency"), str):
        return None
    return data


class Subscriptions:
    def __init__(self, vault):
        self.vault = vault
        self.cache = {}
        self.wallet = (0, None)

    def status(self, seat, fresh=False):
        now = time.monotonic()
        if fresh or now >= self.cache.get(seat, (0,))[0]:
            self.cache[seat] = (now + 60, check(seat))
        return self.cache[seat][1]

    def made_of(self):
        """What the page says about the explorer on Hermes, or None."""
        if hermes_service.problem():
            return None
        service = hermes_service.service()
        return {"service": service.name, "model": service.default, "key_name": service.key_name, "profile": service.profile}

    def balance(self):
        """The balance, asked for at most once a minute."""
        now = time.monotonic()
        if now >= self.wallet[0]:
            try:
                value = balance()
            except Exception:
                value = None
            self.wallet = (now + 60, value)
        return self.wallet[1]

    def run(self, seat, prompt):
        """Ask one question and return (answer, tokens). Codex gets no shell, search, plugins or hooks, and its sandbox
        keeps it out of the vault."""
        with tempfile.TemporaryDirectory(prefix="aki-study-") as work:
            report = Path(work) / "usage.json"
            service = hermes_service.service() if seat == "hermes" else None
            if service:
                argv = [str(Path.home() / ".local/bin/hermes"), "-p", service.profile, "--usage-file", str(report),
                        "chat", "--safe-mode", "--provider", service.provider, "--model", service.model(),
                        "--reasoning", "low", "--query-file", "-", "--oneshot", "-Q", "-t", "todo", "--max-turns", "1"]
            elif seat == "codex" and self.vault:
                profile = "(version 1)(allow default)(deny file-read* file-write* (subpath " + json.dumps(
                    str(Path(self.vault).resolve())) + "))"
                argv = ["/usr/bin/sandbox-exec", "-p", profile, codex_binary(), "exec", "--ignore-user-config",
                        "--ephemeral", "--skip-git-repo-check", "-s", "read-only", "--json", "-m", MODEL,
                        "-c", 'forced_login_method="chatgpt"', "-c", 'model_provider="openai"',
                        "-c", 'model_reasoning_effort="low"', "-c", 'web_search="disabled"',
                        "--disable", "shell_tool", "--disable", "plugins", "--disable", "apps",
                        "--disable", "hooks", "--disable", "multi_agent", "-"]
            else:
                raise ValueError("Unknown explorer or vault")
            result = subprocess.run(argv, input=prompt, cwd=work, timeout=120, text=True,
                                    env=environment(), capture_output=True, check=True)
            if service:
                data = json.loads(report.read_text())
                if data.get("provider") != service.provider or data.get("failed") or data.get("partial"):
                    raise ValueError("Unverified Hermes turn")
                return result.stdout, data.get("total_including_auxiliary", data)["total_tokens"]
            answer, tokens = "", None
            for line in result.stdout.splitlines():
                event = json.loads(line)
                if event["type"] == "turn.completed":
                    usage = event["usage"]
                    tokens = usage["input_tokens"] + usage["output_tokens"]
                elif event["type"] == "item.completed" and event["item"]["type"] == "agent_message":
                    answer = event["item"]["text"]
            return answer, tokens
