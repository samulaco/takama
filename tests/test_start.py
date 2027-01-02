"""Setting Aki up, starting it, and what the doctor says is missing."""
import http.server
import json
import os
import socket
import tempfile
import textwrap
import threading
import unittest
from pathlib import Path
from unittest import mock

import doctor
import host as host_mod
from core import owner_settings
from agents import read_scope
from server import owner_api
from studio import launch
import start


class Setup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.base, self.home, self.said = self.root / "TAKAMA", self.root / "studio home", []

    def setup(self, **more):
        return start.setup(base=self.base, home=str(self.home), yes=True, say=self.said.append, install=lambda v, s: None, **more)

    def test_setup_makes_a_home_and_keeps_what_is_there(self):
        self.home.mkdir()
        (self.home / "AGENTS.md").write_text("mine")
        config = self.setup()
        self.assertEqual(config, {"home": str(self.home), **start.PORTS})
        self.assertEqual((self.home / "AGENTS.md").read_text(), "mine", "a file that exists is never replaced")
        for name in ("SECURITY.md", "Operations/Personas/Project PM.md", "Projects"):
            self.assertTrue((self.home / name).exists(), name)
        self.assertEqual(start.load(self.base), config)

    def listed(self):
        return read_scope.load(start.paths(self.base)["settings"] / "privacy.json")

    def test_the_owners_private_folders_are_added_and_none_is_taken_off(self):
        (self.home / "Clients" / "Contracts").mkdir(parents=True)
        (self.home / "Cafe\u0301").mkdir()
        self.assertEqual(start.private_folder("Caf\u00e9", self.home), ("Cafe\u0301", True, None))
        self.setup(private=[" clients/ ", "Me", str(self.home / "Clients/Contracts"), "Projects/../Taxes", ""])
        where = start.paths(self.base)
        private, shared, rules = self.listed()
        shipped = read_scope.load(owner_settings.ROOT / "privacy.json")
        self.assertEqual(private, shipped[0] + ["Clients", "Clients/Contracts", "Taxes"], "a full path counts, and names are spelled as on disk")
        self.assertEqual((shared, rules), shipped[1:])
        self.assertEqual(os.stat(where["settings"]).st_mode & 0o777, 0o700)
        self.assertTrue((where["settings"] / "charter.json").is_file())
        said = "\n".join(self.said)
        self.assertIn("Added: Clients, Me, Clients/Contracts, Taxes", said)
        self.assertIn("Taxes is not in your home folder. Check the spelling", said)
        self.assertNotIn("Clients is not in", said)

    def test_a_private_folder_outside_the_home_is_refused_by_name_and_nothing_is_saved(self):
        (self.root / "elsewhere").mkdir()
        self.home.mkdir()
        (self.home / "link").symlink_to(self.root / "elsewhere")
        for bad in ("/etc", "../outside", "~/Documents/Taxes", "link", ".", str(self.home)):
            self.said.clear()
            self.assertIsNone(self.setup(private=["Clients", bad]), bad)
            self.assertTrue([line for line in self.said if line.strip().startswith(bad + " is ")], bad)
            self.assertIsNone(start.load(self.base), bad)
            self.assertFalse((start.paths(self.base)["settings"] / "privacy.json").exists(), bad)

    def test_setup_asks_again_for_a_private_folder_it_cannot_keep(self):
        (self.home / "Finance").mkdir(parents=True)
        answers = iter(["/etc, Finance, Finnance, Clients", "n", "", "Taxes", "y", ""])
        asked = []
        config = start.setup(base=self.base, home=str(self.home), name="Ana", about="", say=self.said.append, install=lambda v, s: None,
                             ask=lambda question: (asked.append(question), next(answers, ""))[1], which=lambda tool: None)
        self.assertIsNotNone(config)
        shipped = read_scope.load(owner_settings.ROOT / "privacy.json")[0]
        self.assertEqual(self.listed()[0], shipped + ["Finance", "Clients", "Taxes"])
        self.assertIn("Finnance is not in your home folder yet", asked[1])
        self.assertIn("Type it again", asked[3])
        said = "\n".join(self.said)
        self.assertIn("Not added: /etc is outside your home folder", said)
        self.assertIn("Not added: Finnance", said)

    def test_running_setup_again_keeps_the_private_folders_and_the_other_lists(self):
        (self.home / "Clients").mkdir(parents=True)
        self.setup(private=["Clients"])
        saved = start.paths(self.base)["settings"] / "privacy.json"
        saved.write_text(json.dumps({**json.loads(saved.read_text()), "shared": ["Skills"]}))
        before = self.listed()
        self.setup()
        self.assertEqual(self.listed(), before)
        saved.write_text("{ broken")
        self.assertIsNone(self.setup())
        self.assertEqual(saved.read_text(), "{ broken", "a list that cannot be read is never replaced")

    def test_the_host_started_here_uses_those_settings_and_its_own_state_and_ports(self):
        config = self.setup(private=["Clients"])
        env = start.environment(config, self.base, old={})
        where = start.paths(self.base)
        self.assertEqual(owner_settings.find("privacy.json", env), where["settings"] / "privacy.json")
        self.assertEqual(host_mod.from_environment(env), {"state_root": str(where["state"]), "port": 7397,
                                                         "nats_port": 4312, "viewer_port": 7398})
        self.assertEqual(host_mod.from_environment({}), {"state_root": None}, "with no settings the host keeps its own defaults")
        self.assertNotIn(host_mod.PORT, start.PORTS.values())
        self.assertNotEqual(where["state"], host_mod.default_state_root())

    def test_a_home_inside_takamas_own_folder_is_refused(self):
        self.assertIsNone(start.setup(base=self.base, home=str(start.paths(self.base)["settings"] / "x"), yes=True,
                                      say=self.said.append))

    def test_the_home_has_the_notes_the_rules_speak_of_in_the_owners_name(self):
        config = self.setup(name="Ana Maria", about="I make films.")
        self.assertEqual(config["name"], "Ana Maria")
        for name in ("Me/Me.md", "Me/SOUL.md", "Operations/Now.md", "Operations/Agent Handoffs/ACTIVE-CLAIMS.md",
                     "Templates/Project.md", "Decisions", "Knowledge", "Sources", "Skills", "Inbox", "Journal", "Archive"):
            self.assertTrue((self.home / name).exists(), name)
        me = (self.home / "Me/Me.md").read_text()
        self.assertIn("# Ana Maria", me)
        self.assertIn("I make films.", me)
        self.assertNotIn(start.ABOUT, me)
        self.assertNotIn("{today}", me)
        for path in self.home.rglob("*.md"):
            self.assertIsNone(start.re.search(r"\b" + start.NAME_IN_CODE + r"\b", path.read_text()), path)

    def test_agents_are_told_the_sections_the_starter_personas_have(self):
        told = launch.PRESET.format(preset="Writer")
        for path in (start.HERE / "home/Operations/Personas").glob("*.md"):
            for section in start.re.findall(r"^## (.+)$", path.read_text(), start.re.M):
                self.assertIn(section, told, path.name)

    def test_a_new_project_in_the_starter_home_gets_a_filled_note(self):
        self.setup()
        note = owner_api._project_note(self.home, "Night Ferry", "A film about one lamp.", "2026-01-02")
        for text in ("# Night Ferry", "summary: A film about one lamp.", "created: 2026-01-02", "| 2026-01-02 | Project created in TAKAMA |",
                     "## Current State", "\ntags:\n"):
            self.assertIn(text, note)
        for text in ("{{", "YYYY", "(Project name)"):
            self.assertNotIn(text, note)

    def test_claude_code_finds_the_rules_in_the_starter_home(self):
        self.setup()
        self.assertTrue((self.home / "CLAUDE.md").read_text().startswith("@AGENTS.md"))

    def test_without_a_name_the_code_keeps_its_own_and_a_bad_one_is_refused(self):
        self.assertNotIn("name", self.setup())
        self.assertEqual(start.own_code(None, self.root / "x"), start.HERE)
        for bad in ('A"; import os', "x\\y", "9lives", "a" * 31, "O'Neil"):
            self.assertIsNone(self.setup(name=bad), bad)

    def test_a_named_owner_runs_a_copy_of_the_code_that_says_the_name(self):
        source, target = self.root / "code", self.root / "TAKAMA Code"
        (source / "ui").mkdir(parents=True)
        (source / "home").mkdir()
        one = start.NAME_IN_CODE
        (source / "host.py").write_text('SAY = "Ask %s first. %s\'s call."\nSample = 1\n' % (one, one))
        (source / "after_newline.py").write_text('TEXT = "x\\n%s said"\n' % one)
        (source / "ui" / "a.js").write_text("// %s decides\n" % one)
        (source / "ui" / "pic.bin").write_bytes(b"\x00" + one.encode())
        (source / "home" / "x.md").write_text("left out")
        made = start.own_code("Ana", target, source=source)
        self.assertEqual(made, target)
        self.assertEqual((target / "host.py").read_text(), 'SAY = "Ask Ana first. Ana\'s call."\nSample = 1\n')
        self.assertEqual((target / "ui" / "a.js").read_text(), "// Ana decides\n")
        self.assertEqual((target / "after_newline.py").read_text(), 'TEXT = "x\\nAna said"\n')
        self.assertEqual((target / "ui" / "pic.bin").read_bytes(), b"\x00" + one.encode(), "only text files are rewritten")
        self.assertFalse((target / "home").exists())
        (target / "stale.py").write_text("old")
        self.assertEqual(start.own_code("Ana", target, source=source), target)
        self.assertTrue((target / "stale.py").exists(), "nothing changed, so it was not made again")
        self.assertEqual(start.own_code("Bea", target, source=source), target)
        self.assertFalse((target / "stale.py").exists())
        self.assertIn("Ask Bea first", (target / "host.py").read_text())
        other = self.root / "mine"
        other.mkdir()
        (other / "keep.txt").write_text("x")
        with self.assertRaises(RuntimeError):
            start.own_code("Ana", other, source=source)
        self.assertTrue((other / "keep.txt").exists())

    def test_a_missing_program_is_installed_only_on_a_yes_and_only_with_its_own_command(self):
        ran = []
        found = lambda: [{"name": n, "need": "needed", "ok": n == "nats-py (Python package)", "detail": "", "fix": ""}
                         for n in ("nats-py (Python package)", "nats-server", "claude command line", "codex command line")]
        go = lambda ask, **more: start.setup(base=self.base, home=str(self.home), private=[], name="Ana", about="", ask=ask,
                                             say=self.said.append, install=lambda v, s: None, programs=ran.append,
                                             check=found, which=lambda tool: "/x/npm" if tool == "npm" else None, **more)
        go(lambda question: "")
        go(lambda question: "y", yes=True)
        nothing = lambda: [{**i, "ok": False} for i in found()]
        start.setup(base=self.base, home=str(self.home), yes=True, say=self.said.append, install=lambda v, s: ran.append(v),
                    programs=ran.append, check=nothing, which=lambda tool: "/x/" + tool)
        self.assertEqual(ran, [], "no answer is a no, and --yes never installs anything")
        go(lambda question: "y" if "codex" in question else "n")
        self.assertEqual(ran, [["npm", "install", "-g", "@openai/codex"]])
        self.assertIn("nats-server is missing, and so is brew", "\n".join(self.said))

    def test_homebrew_and_node_are_found_before_the_terminal_knows_them(self):
        tools = self.root / "opt/bin"
        tools.mkdir(parents=True)
        for name in ("brew", "npm"):
            (tools / name).write_text("#!/bin/sh\nexec node \"$@\"\n")
            (tools / name).chmod(0o755)
        (tools / "node").write_text('#!/bin/sh\necho "$@" > "' + str(self.root / "ran") + '"\nexit 7\n')
        (tools / "node").chmod(0o755)
        with mock.patch.object(start, "TOOL_FOLDERS", (str(tools),)), mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}):
            self.assertEqual(start.find_tool("brew"), str(tools / "brew"))
            self.assertEqual(start.how_to_get("npm", start.find_tool), "Get it with this line, then run setup again:  " + str(tools / "brew") + " install node")
            self.assertEqual(start.install_program(["npm", "install", "-g", "x"]), 7, "it runs, finds node beside it and passes the result on")
            self.assertEqual(start.environment({"home": "/h", **start.PORTS}, self.base)["PATH"], "/usr/bin:/bin:" + str(tools))
        self.assertEqual((self.root / "ran").read_text().split(), ["install", "-g", "x"])

    def test_an_installer_that_fails_is_reported_with_what_to_do(self):
        installed = set()
        found = lambda: [{"name": n, "need": "needed", "ok": n in installed or n.startswith("nats"), "detail": "/me/.local/bin/" + n.split()[0], "fix": ""}
                         for n in ("nats-py (Python package)", "nats-server", "claude command line", "codex command line")]

        def go(programs):
            self.said.clear()
            start.setup(base=self.base, home=str(self.home), private=[], name="Ana", about="", ask=lambda question: "y", say=self.said.append,
                        install=lambda v, s: None, programs=programs, check=found, which=lambda tool: "/x/" + tool)
            return "\n".join(self.said)
        said = go(lambda command: 243)
        self.assertIn("claude command line was not installed", said)
        self.assertIn(start.OWN_NPM, said)
        self.assertIn("TAKAMA cannot find it. Open a new Terminal window", go(lambda command: 0))
        with mock.patch.dict(os.environ, {"PATH": "/nowhere"}):
            said = go(lambda command: installed.update(("claude command line", "codex command line")) or 0)
        self.assertNotIn("not installed", said)
        self.assertIn("In a terminal: /me/.local/bin/claude   then: /me/.local/bin/codex", said)

    def test_the_setup_says_what_stays_off_and_what_leaves_the_mac(self):
        self.setup()
        text = "\n".join(self.said)
        for words in ("looking things up online", "Open Studio", "127.0.0.1", "company whose model runs it", "PRIVACY.md"):
            self.assertIn(words, text)


STAND_IN = textwrap.dedent('''
    import os, sys, pathlib
    from http.server import BaseHTTPRequestHandler, HTTPServer
    state = pathlib.Path(os.environ["TAKAMA_STATE"]); state.mkdir(parents=True, exist_ok=True)
    (state / "seen.json").write_text(__import__("json").dumps({k: v for k, v in os.environ.items() if k.startswith("TAKAMA_")}))
    (state / "owner-token").write_text("key123")
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
            if self.path == "/stop": sys.exit(0)
        def log_message(self, *a): pass
    server = HTTPServer(("127.0.0.1", int(os.environ["TAKAMA_PORT"])), H)
    server.timeout = 0.2
    import time; end = time.time() + 3
    while time.time() < end: server.handle_request()
''')


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.base = self.root / "TAKAMA"
        self.said, self.opened = [], []
        port = start.free_port(7600)
        self.config = {"home": str(self.root / "home"), "port": port, "viewer_port": port + 1, "nats_port": port + 2}
        self.host = self.root / "stand_in_host.py"
        self.host.write_text(STAND_IN)

    def run_it(self, **more):
        return start.run(self.config, base=self.base, host=self.host, opener=self.opened.append, say=self.said.append,
                         **{"check": False, "wait": 10, "others": (), **more})

    def test_it_starts_the_host_waits_for_it_and_opens_the_page_with_the_key(self):
        self.assertEqual(self.run_it(), 0)
        self.assertEqual(self.opened, ["http://127.0.0.1:%d/space.html#k=key123" % self.config["port"]])
        seen = json.loads((start.paths(self.base)["state"] / "seen.json").read_text())
        self.assertEqual(seen["TAKAMA_HOME"], self.config["home"])
        self.assertEqual(seen["TAKAMA_SETTINGS"], str(start.paths(self.base)["settings"]))
        self.assertEqual(seen["TAKAMA_LAUNCHER"], "1")

    def test_a_host_that_dies_is_reported_and_nothing_opens(self):
        self.host.write_text("import sys; sys.exit(3)")
        self.assertEqual(self.run_it(), 3)
        self.assertEqual(self.opened, [])

    def test_it_refuses_while_another_takama_answers(self):
        class Health(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
            def log_message(self, *a): pass
        server = http.server.HTTPServer(("127.0.0.1", 0), Health)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.assertEqual(self.run_it(**{"others": (server.server_address[1],)}), 1)
        self.assertIn("Another TAKAMA is running", self.said[-1])
        self.assertEqual(self.opened, [])

    def test_without_what_it_needs_it_does_not_start(self):
        go = lambda: start.run(self.config, base=self.base, host=self.host, opener=self.opened.append, say=self.said.append, wait=5, others=())
        self.assertEqual(go(), 1, "no list of private folders")
        self.assertIn("list of private folders is missing", self.said[-1])
        settings = start.paths(self.base)["settings"]
        settings.mkdir(parents=True)
        (settings / "privacy.json").write_text("{}")
        self.assertEqual(go(), 1, "the home folder has no rule files")
        self.assertEqual(self.opened, [])
        self.assertIn("python3 start.py --setup", self.said[-1])


class DoubleClick(unittest.TestCase):
    def test_the_files_to_double_click_may_run_and_name_a_script_that_is_there(self):
        files = sorted(start.HERE.glob("*.command"))
        if not (start.HERE / "Start TAKAMA.command").is_file():
            self.skipTest("this folder has launchers of its own")
        self.assertEqual([f.name for f in files], ["Install TAKAMA.command", "Start TAKAMA.command"])
        for path in files:
            self.assertTrue(os.access(path, os.X_OK), path.name + " must be executable, or the Mac refuses to open it")
            self.assertTrue(path.read_text().startswith("#!/bin/sh\n"))
            self.assertIn("python3 start.py", path.read_text())


class Doctor(unittest.TestCase):
    def check(self, **more):
        base = dict(environment={}, which=lambda name: None, module=lambda name: None, home="/nowhere",
                    system=lambda: "Darwin", version=(3, 9, 0))
        return {i["name"]: i for i in doctor.check(**{**base, **more})}

    def test_what_is_missing_is_named_with_what_to_do(self):
        found = self.check()
        self.assertFalse(doctor.ready(found.values()))
        self.assertIn("pip install nats-py", found["nats-py (Python package)"]["fix"])
        self.assertIn("start.py --setup", found["home folder with its rule files"]["fix"])
        self.assertEqual(found["ffmpeg"]["need"], "optional")
        self.assertIn("MISSING", doctor.table(found.values()))

    def test_another_system_or_an_old_python_is_not_ready(self):
        self.assertFalse(self.check(system=lambda: "Linux")["macOS"]["ok"])
        self.assertFalse(self.check(version=(3, 8, 0))["Python 3.9 or later"]["ok"])

    def test_a_brands_version_is_shown_and_an_old_codex_is_named(self):
        for said, old in (("codex-cli 0.176.2", True), ("codex-cli 0.177.0", False), ("codex-cli 1.2", False), (None, False)):
            found = self.check(which=lambda name: "/x/" + name, program=lambda path: said if path == "/x/codex" else "2.1.319 (Claude Code)")
            table = doctor.table(found.values())
            self.assertTrue(found["codex command line"]["ok"], "an old one is named, not refused")
            self.assertEqual("older than 0.177" in table, old, said)
            self.assertIn("/x/claude  2.1.319 (Claude Code)", table)
        self.assertIsNone(doctor.program_version("/no/such/program"))

    def test_the_list_does_not_name_the_macs_user(self):
        user = str(Path.home())
        table = doctor.table(self.check(which=lambda name: user + "/.local/bin/" + name, home=user + "/TAKAMA", program=lambda path: None).values())
        self.assertNotIn(user, table)
        self.assertIn("~/.local/bin/claude", table)
        self.assertIn("Missing in ~/TAKAMA", table)
        self.assertEqual(doctor.short(user + "-2/TAKAMA"), user + "-2/TAKAMA", "another user's folder is left as it is")

    def test_a_taken_port_is_seen(self):
        with socket.socket() as held:
            held.bind(("127.0.0.1", 0))
            port = held.getsockname()[1]
            self.assertFalse(self.check(ports=[port])["port " + str(port)]["ok"])
        self.assertTrue(self.check(ports=[port])["port " + str(port)]["ok"])


if __name__ == "__main__":
    unittest.main()
