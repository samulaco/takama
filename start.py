#!/usr/bin/env python3
"""Start TAKAMA with one command: the demo the first time, your studio once it is set up.

    python3 start.py --demo      made-up projects and simulated agents; nothing is installed or spent
    python3 start.py --setup     set up a real studio; asks before each thing it installs
    python3 start.py --check     only list what TAKAMA needs and what was found

A studio started here has its own state folder and ports, apart from any other TAKAMA on the Mac.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import unicodedata
import urllib.request
import webbrowser
from pathlib import Path

import doctor
from core import vault_home

HERE = Path(__file__).resolve().parent
BASE = Path.home() / "Library" / "Application Support" / "TAKAMA"  # closed to every agent (grants.private_roots)
PORTS = {"port": 7397, "viewer_port": 7398, "nats_port": 4312}
OTHERS = (7387, 7377, 7375)  # ports another TAKAMA on this Mac may use
ALWAYS_PRIVATE = ("Me", "Journal", "Inbox", "Archive", "Scratch")
NAME_IN_CODE = "Robin"  # the owner's name as the code spells it
NAME = re.compile(r"[^\W\d_][\w \-]{0,29}")  # a name that is safe inside the code
TEXT = {".py", ".js", ".cjs", ".mjs", ".json", ".md", ".css", ".html", ".txt", ".svg"}
NOT_CODE = {".git", "__pycache__", "node_modules", "runtime", "docs", "home"}
MADE_FROM = ".made-from"
ABOUT = "(One or two lines on what you do and what you are working on.)"  # as the starter home has it
# What setup can install on a yes: the check's name for it, the installer, the command.
INSTALLS = (
    ("nats-server", "brew", ["brew", "install", "nats-server"]),
    ("claude command line", "npm", ["npm", "install", "-g", "@anthropic-ai/claude-code"]),
    ("codex command line", "npm", ["npm", "install", "-g", "@openai/codex"]),
)
TOOL_FOLDERS = ("/opt/homebrew/bin", "/usr/local/bin")  # where Homebrew and Node put programs, on the PATH or not yet
OWN_NPM = "npm config set prefix ~/.local"  # npm then installs in the user folder, where runtime_binaries looks too


def paths(base=BASE):
    base = Path(base)
    return {"config": base / "studio.json", "state": base / "studio", "settings": base / "studio-settings",
            "venv": base / "studio-venv", "code": base.parent / (base.name + " Code")}


def load(base=BASE):
    try:
        return json.loads(paths(base)["config"].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def answers(url, timeout=1.5):
    try:
        with urllib.request.urlopen(url + "/api/health", timeout=timeout) as reply:
            return reply.status == 200
    except Exception:
        return False


def free_port(start):
    for port in range(start, start + 50):
        if doctor.port_free(port):
            return port
    raise RuntimeError("no free port near " + str(start))


def show(url, opener=None):
    if opener:
        opener(url)
    elif sys.platform == "darwin":
        subprocess.run(["/usr/bin/open", url])
    else:
        webbrowser.open(url)


# -- the owner's name ------------------------------------------------------------------------------

def named(text, name):
    """The text with the owner's name in place of the one the code is written with."""
    return text if not name or name == NAME_IN_CODE else re.sub(r"(?:\b|(?<=\\[ntr]))" + NAME_IN_CODE + r"\b", lambda found: name, text)


def own_code(name, target, *, source=HERE):
    """The folder to run from. With another name it is a copy of the code that says it everywhere, made again when the
    code or the name changes. Keep it outside the settings folder."""
    if not name or name == NAME_IN_CODE:
        return Path(source)
    source, target = Path(source), Path(target)
    files = [p for p in sorted(source.rglob("*"))
             if p.is_file() and not p.is_symlink() and not set(p.relative_to(source).parts) & NOT_CODE]
    stamp = json.dumps([name, len(files), max(p.stat().st_mtime_ns for p in files)])
    mark = target / MADE_FROM
    if mark.is_file() and mark.read_text(encoding="utf-8") == stamp:
        return target
    if target.exists() and not mark.is_file():
        raise RuntimeError(str(target) + " exists and was not made by TAKAMA. Move it away first.")
    shutil.rmtree(target, ignore_errors=True)
    for path in files:
        out = target / path.relative_to(source)
        out.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix in TEXT:
            out.write_text(named(path.read_text(encoding="utf-8"), name), encoding="utf-8")
            shutil.copymode(path, out)
        else:
            shutil.copy2(path, out)
    mark.write_text(stamp, encoding="utf-8")
    return target


# -- the demo --------------------------------------------------------------------------------------

def demo(*, python=sys.executable, opener=None, say=print, popen=subprocess.Popen, code=HERE):
    port = free_port(7480)
    viewer = free_port(port + 1)
    child = popen([python, "-u", str(Path(code) / "demo" / "demo_host.py"), "--port", str(port), "--viewer-port", str(viewer)],
                  stdout=subprocess.PIPE, text=True, cwd=str(code))
    link = None
    for line in child.stdout:
        say(line.rstrip())
        if line.startswith("demo: "):
            link = line.split(" ", 1)[1].strip()
            break
    if not link:
        say("The demo did not start.")
        return 1
    show(link, opener)
    say("The demo is open in your browser. Ctrl-C here closes it.")
    try:
        return child.wait()
    except KeyboardInterrupt:
        child.terminate()
        return 0


# -- setting up a studio ---------------------------------------------------------------------------

def make_home(home, name=None, about=None):
    """The starter home, written with the owner's name. A file that exists is never replaced. Returns what was added.
    The two rule files come from this vault's own when the starter has none."""
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    made = []

    def place(source, target):
        if source.suffix == ".md":
            text = named(source.read_text(encoding="utf-8"), name).replace("{today}", time.strftime("%Y-%m-%d"))
            target.write_text(text.replace(ABOUT, about.strip()) if about and about.strip() else text, encoding="utf-8")
        else:
            shutil.copy2(source, target)
    for source in sorted((HERE / "home").rglob("*")):
        target = home / source.relative_to(HERE / "home")
        if source.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            place(source, target)
            made.append(str(target.relative_to(home)))
    for rule in ("AGENTS.md", "SECURITY.md"):
        source = vault_home.find() / rule
        if not (home / rule).exists() and source.is_file():
            place(source, home / rule)
            made.append(rule)
    return made


def private_folder(typed, home):
    """(folder, found, why) for a private folder as the owner typed it: its path in the home folder as the disk spells it and
    whether it is there, or None and why it cannot be on the list. Links are followed, since the sandboxes match real paths."""
    home = Path(os.path.realpath(home))
    path = Path(os.path.realpath(home / Path(typed).expanduser()))
    if not path.is_relative_to(home):
        return None, False, typed + " is outside your home folder (" + str(home) + "), and no agent is given anything out there. This list is for folders inside it."
    if path == home:
        return None, False, typed + " is the whole home folder. Name a folder inside it."
    here, found = home, True
    fold = lambda name: unicodedata.normalize("NFC", name).casefold()   # an accent has two spellings on a Mac
    for part in path.relative_to(home).parts:
        names = os.listdir(here) if here.is_dir() else []
        same = part if part in names else next((n for n in names if fold(n) == fold(part)), None)
        here, found = here / (same or part), same is not None
    return here.relative_to(home).as_posix(), found, None


def privacy_for(extra, saved=None):
    """The shipped lists, or the owner's ``saved`` ones, with more private folders added. No private folder is ever taken
    off here."""
    data = json.loads((HERE / "privacy.json").read_text(encoding="utf-8"))
    shipped = data["private"]
    data.update(saved or {})
    private = []
    for name in [*shipped, *data["private"], *ALWAYS_PRIVATE, *extra]:
        if name.casefold() not in [p.casefold() for p in private]:
            private.append(name)
    data["private"] = private
    return data


def ask_private(home, ask, say):
    """The owner's own private folders. Each one is added, or refused with the reason and asked for again."""
    kept = []
    question = "   Add your own, relative to the home folder, separated by commas (Enter for none): "
    while True:
        typed = [name.strip() for name in ask(question).split(",") if name.strip()]
        again = False
        for name in typed:
            folder, found, why = private_folder(name, home)
            if why:
                again = True
                say("   Not added: " + why)
            elif found or ask("   " + folder + " is not in your home folder yet. If the spelling is right, it is closed as soon as you "
                              "make it. Keep it on the list? [Y/n] ").strip().lower() not in ("n", "no"):
                kept.append(folder)
            else:
                again = True
                say("   Not added: " + folder)
        if not again:
            return kept
        question = "   Type it again, or press Enter to go on without it: "


def with_tools(path=None):
    """The PATH with Homebrew's and Node's folders after it. A Terminal opened before Homebrew was set up lacks them."""
    folders = (path or os.environ.get("PATH") or os.defpath).split(os.pathsep)
    return os.pathsep.join(folders + [folder for folder in TOOL_FOLDERS if folder not in folders])


def find_tool(name):
    return shutil.which(name, path=with_tools())


def how_to_get(tool, which):
    if tool == "brew":
        return "Get it at https://brew.sh, then run setup again."
    return "Get it with this line, then run setup again:  " + ("brew" if shutil.which("brew") else which("brew") or "brew") + " install node"


def not_installed(item, tool, code):
    """What to do when an installer ran and the program is still not there."""
    if not code:
        return item + " was installed, but TAKAMA cannot find it. Open a new Terminal window and run setup again."
    if tool == "npm":
        return (item + " was not installed; the lines above say why. If they say EACCES or permission denied, npm may not write where "
                "Node.js is. Run this once, then run setup again:  " + OWN_NPM)
    return item + " was not installed; the lines above say why. Correct that, then run setup again."


def sign_in(items):
    """The command that opens each brand's sign-in: its name, or its full path when Terminal does not know the name."""
    found = {i["name"].split(" ")[0]: i for i in items if i["name"].endswith("command line")}
    return "   then: ".join(brand if shutil.which(brand) or not found[brand]["ok"] else shlex.quote(found[brand]["detail"])
                            for brand in ("claude", "codex"))


def setup(*, base=BASE, home=None, private=None, ask=input, say=print, install=None, yes=False, name=None, about=None,
          programs=None, which=find_tool, check=None):
    """Ask for the owner's choices, write the settings and offer to install what is missing. Returns the config, or None.
    ``yes`` answers the questions about folders, never the ones about installing programs."""
    where = paths(base)
    old = load(base) or {}
    say("\nTAKAMA setup. Nothing here starts an agent or spends anything.\n")
    # The owner and the home folder
    default_name = name or old.get("name") or NAME_IN_CODE
    if name is None and not yes:
        default_name = ask("Your first name, as agents and the page will say it [" + default_name + "]: ").strip() or default_name
        if about is None:
            about = ask("One line on what you do, for the note agents read about you (Enter to skip): ")
    name = " ".join(default_name.split())
    if not NAME.fullmatch(name):
        say("Use letters, digits, spaces or hyphens for the name, 30 at most, starting with a letter.")
        return None
    default_home = home or old.get("home") or str(Path.home() / "TAKAMA")
    if home is None and not yes:
        typed = ask("1. Home folder, where your projects live [" + default_home + "]: ").strip()
        default_home = typed or default_home
    home = Path(default_home).expanduser().resolve()
    own = Path(os.path.realpath(base))
    if own in (home, *home.parents) or home in own.parents:
        say("That folder holds TAKAMA's own settings, or is held by them. Choose another.")
        return None
    made = make_home(home, name, about)
    say("   " + str(home) + (": added " + ", ".join(made[:6]) + (" and more" if len(made) > 6 else "") if made else ": nothing added, it has its files"))

    # Private folders and settings
    own_list = where["settings"] / "privacy.json"
    try:
        saved = json.loads(own_list.read_text(encoding="utf-8")) if own_list.exists() else None
        before = privacy_for([], saved)["private"]
    except (ValueError, TypeError, KeyError, AttributeError):
        say("Your private folders in " + str(own_list) + " cannot be read. Correct that file, or move it away to start a new list.")
        return None
    if old and saved is None:
        say("\nThe list of private folders from your last setup is gone. This starts a new one: name yours again.")
    say("\n2. Private folders. No agent can read these, whatever it is asked:")
    say("   " + ", ".join(before))
    if private is None and not yes:
        added = ask_private(home, ask, say)
    else:
        named_folders = [name.strip() for name in private or [] if name.strip()]
        checked = [private_folder(name, home) for name in named_folders]
        for _, _, why in checked:
            if why:
                say("   " + why)
        if any(why for _, _, why in checked):
            say("   No private folder was saved. Correct the list and run setup again.")
            return None
        for folder, found, _ in checked:
            if not found:
                say("   " + folder + " is not in your home folder. Check the spelling: it is closed only once a folder has that name.")
        added = [folder for folder, _, _ in checked]
    data = privacy_for(added, saved)
    if added:
        say("   Added: " + ", ".join(dict.fromkeys(added)) + ". No agent can read them from the next time you start TAKAMA.")
    where["settings"].mkdir(parents=True, exist_ok=True)
    os.chmod(where["settings"], 0o700)
    own_list.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    if not (where["settings"] / "charter.json").exists():
        shutil.copy2(HERE / "charter.json", where["settings"] / "charter.json")
    config = {"home": str(home), **{k: old.get(k, v) for k, v in PORTS.items()}}
    if name != NAME_IN_CODE:
        config["name"] = name
    where["config"].parent.mkdir(parents=True, exist_ok=True)
    where["config"].write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    say("   Saved in " + str(where["settings"]) + ", a folder agents cannot open.")
    say("   Edit privacy.json there to change the lists, and charter.json for how many agents may run.")
    say("\n3. What stays off until you switch it on, on the page:")
    say("   - looking things up online, for each agent")
    say("   - the Open Studio, the table shared by all projects")
    say("   - every agent start outside your standing rules: it waits for your approval")
    say("   The page answers only on this Mac (127.0.0.1) and needs the key in its link.")
    say("   What an agent reads does go to the company whose model runs it. PRIVACY.md lists all of it.\n")

    # What is missing on this Mac
    say("4. What TAKAMA needs on this Mac:")
    python = interpreter(base)
    check = check or (lambda: doctor.check(home=home, module=lambda module: has_module(python, module)))
    items = check()
    if not next(i for i in items if i["name"].startswith("nats-py"))["ok"]:
        if not yes and ask("   The nats-py package is missing. Install it into TAKAMA's own environment now? [y/N] ").strip().lower() in ("y", "yes"):
            (install or install_client)(where["venv"], say)
            python = interpreter(base)
            items = check()
    for item, tool, command in INSTALLS:
        found = next(i for i in items if i["name"] == item)
        if found["ok"]:
            continue
        if not which(tool):
            say("   " + item + " is missing, and so is " + tool + ", which would install it. " + how_to_get(tool, which))
            continue
        line = " ".join(command)
        if yes or ask("   " + item + " is missing. Run: " + line + " ? [y/N] ").strip().lower() not in ("y", "yes"):
            continue
        say("   Running: " + line)
        code = (programs or install_program)(command)
        items = check()
        if not next(i for i in items if i["name"] == item)["ok"]:
            say("   " + not_installed(item, tool, code))
    say(doctor.table(items))
    say("Claude Code and Codex each need you signed in once before the first start. In a terminal: " + sign_in(items))
    return config


def install_program(command):
    """Only on the owner's yes, and only one of the commands in INSTALLS."""
    return subprocess.run(command, env={**os.environ, "PATH": with_tools()}).returncode


def interpreter(base=BASE):
    own = paths(base)["venv"] / "bin" / "python"
    return str(own) if own.is_file() else sys.executable


def has_module(python, name):
    if python == sys.executable:
        import importlib.util
        return importlib.util.find_spec(name)
    return subprocess.run([python, "-c", "import importlib.util,sys;sys.exit(0 if importlib.util.find_spec(%r) else 1)" % name]).returncode == 0


def install_client(venv, say=print):
    """Only on the owner's yes: an environment of TAKAMA's own with the one package the host needs."""
    say("   Creating " + str(venv) + " and installing nats-py from the Python package index ...")
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    subprocess.run([str(Path(venv) / "bin" / "python"), "-m", "pip", "install", "--quiet", "nats-py>=2.6,<3"], check=True)


# -- starting the studio ---------------------------------------------------------------------------

def environment(config, base=BASE, old=None):
    where = paths(base)
    env = dict(os.environ if old is None else old)
    env.update({"TAKAMA_HOME": config["home"], "TAKAMA_STATE": str(where["state"]), "TAKAMA_SETTINGS": str(where["settings"]),
                "TAKAMA_PORT": str(config["port"]), "TAKAMA_VIEWER_PORT": str(config["viewer_port"]),
                "TAKAMA_NATS_PORT": str(config["nats_port"]), "TAKAMA_LAUNCHER": "1",
                "PATH": with_tools(env.get("PATH"))})   # npm's command lines start node by name
    server = doctor.nats_server(env)
    if server:
        env["TAKAMA_NATS_BIN"] = server
    return env


def run(config, *, base=BASE, host=None, opener=None, say=print, wait=30, check=True, popen=subprocess.Popen, others=OTHERS):
    """Start the host, open its page and wait until it ends. Refuses while another TAKAMA is running.
    Ctrl-C reaches the host too, which stops its agents before it ends."""
    where = paths(base)
    url = "http://127.0.0.1:" + str(config["port"])
    key = where["state"] / "owner-token"

    def page():
        show(url + "/space.html#k=" + key.read_text(encoding="utf-8").strip(), opener)

    if answers(url) and key.is_file():
        say("TAKAMA is already running; opening it.")
        page()
        return 0
    for other in others:
        if answers("http://127.0.0.1:" + str(other)):
            say("Another TAKAMA is running on port " + str(other) + ". Close it first: only one may run at a time.")
            return 1
    python = interpreter(base)
    if check:
        if not (where["settings"] / "privacy.json").is_file():
            say("Your list of private folders is missing in " + str(where["settings"]) + ", so TAKAMA will not start: agents could read "
                "folders you closed. Put it back from a backup, or run python3 start.py --setup and name them again.")
            return 1
        items = doctor.check(home=config["home"], module=lambda name: has_module(python, name),
                             ports=[config[k] for k in PORTS])
        if not doctor.ready(items):
            say(doctor.table(items))
            say("Run: python3 start.py --setup")
            return 1
    code = HERE if host else own_code(config.get("name"), where["code"])
    say("Starting TAKAMA on " + url + " ...")
    child = popen([python, "-u", str(host or code / "host.py")], env=environment(config, base), cwd=str(code))
    until = time.time() + wait
    while time.time() < until and child.poll() is None and not (answers(url, 1) and key.is_file()):
        time.sleep(0.5)
    if child.poll() is not None:
        say("TAKAMA stopped while starting; see the messages above.")
        return child.returncode or 1
    if not key.is_file():
        say("TAKAMA did not answer within " + str(wait) + " s; see the messages above.")
        child.terminate()
        return 1
    page()
    try:
        return child.wait()
    except KeyboardInterrupt:
        return child.wait()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Start TAKAMA.")
    parser.add_argument("--demo", action="store_true", help="made-up projects and simulated agents")
    parser.add_argument("--setup", action="store_true", help="set up a real studio")
    parser.add_argument("--check", action="store_true", help="list what TAKAMA needs")
    parser.add_argument("--home", help="the home folder, for --setup")
    parser.add_argument("--name", help="your first name, for --setup")
    parser.add_argument("--private", help="more private folders for --setup, separated by commas")
    parser.add_argument("--yes", action="store_true", help="--setup without questions; it installs nothing")
    args = parser.parse_args(argv)
    if args.check:
        config = load() or {}
        items = doctor.check(home=config.get("home"), module=lambda name: has_module(interpreter(), name))
        print(doctor.table(items))
        return 0 if doctor.ready(items) else 1
    if args.demo:
        return demo(code=own_code((load() or {}).get("name"), paths()["code"]))
    if args.setup:
        private = args.private.split(",") if args.private else None
        return 0 if setup(home=args.home, private=private, yes=args.yes, name=args.name) else 1
    config = load()
    if config:
        return run(config)
    print("No studio is set up on this Mac yet, so this is the demo. For a real one: python3 start.py --setup\n")
    return demo()


if __name__ == "__main__":
    sys.exit(main())
