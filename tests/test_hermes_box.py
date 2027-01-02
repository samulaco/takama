"""Hotaru's Hermes: what his box opens, his daily money, his words, and one turn around a pretend Hermes."""
from pathlib import Path
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from agents import hermes_box
from agents import hermes_service
from agents import providers
from agents import session_words
import sandbox_case

HERMES = """#!%s
import json, os, sys, urllib.request
args = sys.argv[1:]
with open(args[args.index("--query-file") + 1]) as f: question = f.read()
with open(%r, "a") as f: f.write(json.dumps({"args": args, "question": question, "home": os.environ["HERMES_HOME"]}) + "\\n")
if "ask" in question:
    body = {"model": "deepseek-flash", "messages": [{"role": "user", "content": "x"}]}
    request = urllib.request.Request(os.environ["DEEPSEEK_BASE_URL"] + "/chat/completions", json.dumps(body).encode(),
                                     {"authorization": "Bearer " + os.environ["DEEPSEEK_API_KEY"]})
    try: urllib.request.urlopen(request, timeout=5)
    except Exception as exc: print("API error", exc, file=sys.stderr)
print("session_id: ses_%%d" %% (2 if "--resume" in args else 1), file=sys.stderr)
sys.exit(3 if "fail" in question else 0)
"""


class BoxCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.his, self.work = self.root / "vault/Projects/Hotaru", self.root / "work"
        for folder in (self.his / "TAKAMA/threads", self.root / "vault/Projects/Koma", self.work, self.root / "agent"):
            folder.mkdir(parents=True)
        (self.his / "a.md").write_text("mine")
        (self.his / "TAKAMA/threads/t.md").write_text("closed")
        (self.root / "vault/Projects/Koma/k.md").write_text("Koma")
        (self.root / "agent/access.json").write_text("{}")
        (self.root / "agent/token").write_text("other")
        self.box = hermes_box.of(self.root / "state")
        self.flags = hermes_box.furnish(self.box, server={"command": sys.executable, "args": []}, access_file=self.root / "agent/access.json",
                                        work=self.work, folder=str(self.his), writes=[str(self.his)], kept=[str(self.his / "TAKAMA/threads")],
                                        ports=[7388], wait=60)


class Box(BoxCase):
    def test_its_path_leaves_room_for_a_socket(self):
        owners = Path("/Users/a-long-user-name/Library/Application Support/TAKAMA/aki")
        with mock.patch("os.path.realpath", str):
            self.assertLess(len(str(hermes_box.of(owners).home / "gateway.sock")), 104)

    def test_only_its_own_flags_name_a_box(self):
        self.assertEqual(hermes_box.box_of({"flags": self.flags}).root, self.box.root)
        for flags in (None, [], ["--takama-box"], ["--takama-box", "relative"], ["--other", "/x"]):
            with self.assertRaises(providers.ProviderError):
                hermes_box.box_of({"flags": flags})

    def test_hermes_starts_without_its_own_memory_and_the_key_is_in_no_file(self):
        settings = json.loads(self.box.settings.read_text())
        self.assertEqual(settings["memory"], {"memory_enabled": False, "user_profile_enabled": False})
        self.assertEqual(settings["model"], {"provider": "deepseek", "default": "deepseek-flash"})
        self.assertEqual(list(settings["mcp_servers"]), ["takama"])
        self.assertEqual(set(json.loads(self.box.forward.read_text())), {"limit", "spent", "hide"})
        for path in (self.box.settings, self.box.forward):
            self.assertEqual(path.stat().st_mode & 0o77, 0, path.name)

    @sandbox_case.needs_seatbelt
    def test_the_box_opens_his_folder_and_nothing_else_of_the_owner(self):
        (self.work / hermes_box.QUESTION).write_text("question")
        (self.work / "AGENTS.md").write_text("rules")
        code = """
import os, socket, sys
def tried(work):
    try: work(); return True
    except OSError: return False
def write(path):
    with open(path, "a") as f: f.write("x")
for way, path in (line.split(" ", 1) for line in sys.argv[1:]):
    print(way, tried(lambda: open(path).read() if way == "read" else write(path)))
"""
        may = ["read " + str(self.his / "a.md"), "write " + str(self.his / "new.md"), "write " + str(self.box.home / "x"),
               "read " + str(self.work / hermes_box.QUESTION), "read " + str(self.root / "agent/access.json")]
        never = ["read " + str(self.his / "TAKAMA/threads/t.md"), "write " + str(self.his / "TAKAMA/threads/t.md"),
                 "read " + str(self.root / "vault/Projects/Koma/k.md"), "write " + str(self.root / "vault/Projects/Koma/k.md"),
                 "read " + str(self.root / "agent/token"), "write " + str(self.root / "agent/access.json"), "read " + str(self.work / "AGENTS.md"),
                 "write " + str(self.box.forward), "read " + str(self.box.spent), "write " + str(self.box.profile), "write " + str(self.root / "x")]
        self.box.spent.write_text("{}")
        done = subprocess.run(["/usr/bin/sandbox-exec", "-f", str(self.box.profile), sys.executable, "-I", "-B", "-c", code, *may, *never],
                              capture_output=True, text=True, cwd=str(self.his))
        answers = [line.endswith("True") for line in done.stdout.splitlines()]
        self.assertEqual(answers, [True] * len(may) + [False] * len(never), done.stderr[-300:])

    def test_the_network_is_this_mac_only_and_takamas_own_ports_stay_shut(self):
        text = self.box.profile.read_text()
        self.assertIn("(deny network-outbound)", text)
        self.assertIn('(deny network-outbound (remote ip "localhost:7388"))', text)
        opening = self.box.opening.read_text()
        self.assertNotIn("(deny network-outbound)\n", opening, "Hermes's packages are fetched before his folder is in the box")
        self.assertNotIn(str(self.his), opening)


class Money(BoxCase):
    def test_a_new_day_starts_with_the_whole_amount(self):
        now = time.time()
        self.assertEqual(hermes_box.money(self.box, now)["limit"], hermes_box.DAILY)
        hermes_box.set_limit(self.box, 2)
        self.box.spent.write_text(json.dumps({"days": {time.strftime("%Y-%m-%d", time.localtime(now)): .5}, "size": 900}))
        today, tomorrow = hermes_box.money(self.box, now), hermes_box.money(self.box, now + 86400)
        self.assertEqual((today["spent"], today["left"], tomorrow["left"]), (.5, 1.5, 2))
        self.assertTrue(now < today["until"] <= now + 86400 + 3600)
        self.assertEqual(hermes_box.fill(self.box), (900, 200_000))

    def test_a_refusal_ends_the_day_until_the_amount_is_raised(self):
        now = time.time()
        hermes_box.set_limit(self.box, 1)
        self.box.spent.write_text(json.dumps({"days": {time.strftime("%Y-%m-%d", time.localtime(now)): .97}, "stopped": now, "stopped_at": 1}))
        self.assertEqual(hermes_box.money(self.box, now)["left"], 0)
        self.assertEqual(hermes_box.money(self.box, now + 86400)["left"], 1)
        hermes_box.set_limit(self.box, 2)
        self.assertAlmostEqual(hermes_box.money(self.box, now)["left"], 1.03)

    def test_the_amount_stays_within_reason_and_survives_a_restart(self):
        for bad in (0, -1, hermes_box.MOST_DAILY + 1, True, "2", None, float("nan")):
            with self.assertRaises(ValueError):
                hermes_box.set_limit(self.box, bad)
        hermes_box.set_limit(self.box, .5)
        hermes_box.furnish(self.box, server={"command": sys.executable, "args": []}, access_file=self.root / "agent/access.json",
                           work=self.work, folder=str(self.his), writes=[], kept=[], ports=[], wait=60)
        self.assertEqual(hermes_box.money(self.box)["limit"], .5)


class Words(BoxCase):
    def test_what_he_wrote_and_thought_is_read_once_in_order(self):
        path = self.box.home / hermes_box.RECORD
        self.assertIsNone(hermes_box.record(self.box))
        db = sqlite3.connect(path)
        db.executescript("""create table messages(id integer primary key, session_id, role, content, reasoning, timestamp);
            create table sessions(id, started_at); insert into sessions values ('old', 5), ('new', 50);
            insert into messages values (1, 'new', 'user', 'a question', null, 50), (2, 'new', 'assistant', 'I look.', 'The sea?', 51),
                                        (3, 'new', 'tool', 'a file', null, 52), (4, 'new', 'assistant', '', 'Slower.', 53);""")
        db.commit()
        db.close()
        agent = {"provider": hermes_box.NAME, "flags": self.flags, "session": None}
        self.assertEqual(session_words.log(agent), path, "his words show before his first turn ends")
        words, last = session_words.read(path, 0)
        self.assertEqual([(w["kind"], w["what"], w["at"]) for w in words], [("thinking", "The sea?", 51), ("said", "I look.", 51), ("thinking", "Slower.", 53)])
        self.assertEqual(session_words.read(path, last), ([], last))
        self.assertEqual([hermes_box.newest(self.box, since) for since in (0, 10, 60)], ["new", "new", None])

    def test_a_link_in_its_place_is_not_followed(self):
        (self.box.home / hermes_box.RECORD).symlink_to(self.root / "vault/Projects/Koma/k.md")
        self.assertIsNone(hermes_box.record(self.box))
        self.assertIsNone(hermes_box.newest(self.box, 0))


class Turns(BoxCase):
    def setUp(self):
        super().setUp()
        self.log = self.root / "log.jsonl"
        program = self.root / "hermes"
        program.write_text(HERMES % (sys.executable, str(self.log)))
        program.chmod(0o755)
        self.brand = hermes_box.BoxedHermes(binary=str(program), python=sys.executable)
        self.brand._version = "1"
        self.box.ready.write_text("1")
        self.brand._in_box = lambda profile, *argv: [str(program), *argv]
        data = json.loads(self.box.forward.read_text())
        self.box.forward.write_text(json.dumps({**data, "upstream": "http://127.0.0.1:1"}))

    def start(self, prompt="Hello"):
        return self.brand.start(providers.LaunchSpec(name="Hotaru", cwd=str(self.work), prompt=prompt, flags=self.flags))

    def ran(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_a_turn_starts_a_session_and_the_next_goes_on_in_it(self):
        self.assertEqual(self.start(), "ses_1")
        self.assertEqual(self.brand.deliver("ses_1", "And now?", cwd=str(self.work), flags=self.flags), "ses_2")
        first, second = self.ran()
        self.assertEqual((first["question"], second["question"], first["home"]), ("Hello", "And now?", str(self.box.home)))
        self.assertEqual(second["args"][-2:], ["--resume", "ses_1"])
        self.assertEqual(self.brand._around, {}, "the forwarder is gone")
        self.assertIn("You are Hotaru", (self.box.home / "SOUL.md").read_text())

    def test_todays_money_used_up_starts_nothing(self):
        self.box.spent.write_text(json.dumps({"days": {time.strftime("%Y-%m-%d"): 1.0}}))
        with self.assertRaises(providers.TurnEnded) as caught:
            self.start()
        self.assertIn(hermes_box.OVER, str(caught.exception))
        self.assertEqual(self.ran(), [])

    def test_a_turn_that_meets_the_limit_ends_and_keeps_its_session(self):
        hermes_box.set_limit(self.box, .01)
        self.box.spent.write_text(json.dumps({"days": {time.strftime("%Y-%m-%d"): .0099}}))
        self.assertEqual(self.start("ask"), "ses_1")
        with self.assertRaises(providers.TurnEnded) as caught:
            self.brand.deliver("ses_1", "ask", cwd=str(self.work), flags=self.flags)
        self.assertIn(hermes_box.OVER, str(caught.exception))

    def test_a_failure_is_said_and_another_model_is_refused(self):
        with self.assertRaises(providers.ProviderError):
            self.start("fail")
        with self.assertRaises(providers.ProviderError):
            self.brand.start(providers.LaunchSpec(name="Hotaru", cwd=str(self.work), prompt="x", flags=self.flags, model="deepseek-pro"))
        self.assertEqual(self.brand._around, {})

    def test_another_service_in_the_settings_gets_its_own_names_and_nothing_of_the_first(self):
        other = hermes_service.Service(name="Moonshot", provider="kimi-coding", url="https://api.moonshot.ai/v1", key_name="KIMI_API_KEY",
                                       url_name="KIMI_BASE_URL", profile="mine", default="kimi-k9",
                                       models={"kimi-k9": {"label": "Kimi", "context": 90_000, "cheaper": None,
                                                           "price": {"input": 1, "cached": .1, "output": 3}}})
        with mock.patch.object(hermes_service, "service", return_value=other):
            self.assertEqual(self.brand._settings(self.box)["model"], {"provider": "kimi-coding", "default": "kimi-k9"}, "an open session")
            self.assertEqual(self.brand._settings(self.box)["memory"], {"memory_enabled": False, "user_profile_enabled": False})
            self.box.spent.write_text(json.dumps({"size": 900}))
            hermes_box.furnish(self.box, server={"command": sys.executable, "args": []}, access_file=self.root / "agent/access.json",
                               work=self.work, folder=str(self.his), writes=[], kept=[], ports=[], wait=60)
            self.assertEqual(json.loads(self.box.settings.read_text())["model"], {"provider": "kimi-coding", "default": "kimi-k9"})
            self.assertEqual(hermes_box.fill(self.box), (900, 90_000))
            self.assertTrue(self.brand._outside()["HERMES_HOME"].endswith("/profiles/mine"))
            try:
                env = self.brand._open(self.box, self.work)
            finally:
                self.brand._close(self.work)
            self.assertTrue(env["KIMI_BASE_URL"].startswith("http://127.0.0.1:"), "only the forwarder leaves the box")
            self.assertNotIn("DEEPSEEK_API_KEY", env)
            self.assertEqual(json.loads(self.box.forward.read_text())["service"]["url"], "https://api.moonshot.ai/v1")
            for model in ("deepseek-flash", "kimi-k8"):
                with self.assertRaisesRegex(providers.ProviderError, "does not know the price"):
                    self.brand.start(providers.LaunchSpec(name="Hotaru", cwd=str(self.work), prompt="x", flags=self.flags, model=model))
        self.assertEqual(self.ran(), [])

    def test_only_a_gateway_in_a_sandbox_is_ever_stopped(self):
        self.assertIsNone(hermes_box.gateway(self.box))
        (self.box.home / "gateway.lock").write_text(json.dumps({"pid": os.getpid(), "start_time": int(time.time() * 100)}))
        self.assertIsNone(hermes_box.gateway(self.box), "this test runs in no sandbox")


if __name__ == "__main__":
    unittest.main()
