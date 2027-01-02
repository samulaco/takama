"""Launch wiring: tokens stay out of argv, private files, registration order, failure cleanup."""
import json
import os
import subprocess
import sys
import time
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agents import delivery
from agents import read_scope
import host as host_mod
from studio import launch
from agents import providers
from studio import studio as studio_mod
from core import threads
from core import write_scope
from core.coordination_store import CoordinationStore
from core.turns import TurnReceipts
from sandbox_case import codex_profile, codex_writable

CODEX = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"


class RecordingAdapter(providers.Provider):
    name = "rec"

    def __init__(self, studio=None, agent_id=None, fail=False):
        self.specs, self.studio, self.agent_id, self.fail = [], studio, agent_id, fail
        self.registered_at_start = None

    def start(self, spec):
        self.specs.append(spec)
        if self.studio is not None:
            self.registered_at_start = self.agent_id in self.studio.agents()
            self.grant_at_start = (self.studio.agents().get(self.agent_id) or {}).get("grant")
        if self.fail:
            raise providers.ProviderError("boom")
        return "sess-1"


class Launching(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(os.path.realpath(self.tmp.name))
        self.vault = root / "vault"
        for folder in ("Projects/Demo/notes", "Projects/Demo/.git", "Inbox", "Decisions"):
            (self.vault / folder).mkdir(parents=True)
        self.state = root / "state"
        self.store = CoordinationStore(self.state / "store")
        self.studio = studio_mod.Studio(self.store, threads.ThreadBook(self.store), None,
                                        delivery.Deliverer({}, None, TurnReceipts(self.store)))
        self.studio.add_world("demo", self.vault / "Projects/Demo")
        self.tokens = host_mod.Tokens(self.store)
        self.saved_root, launch.CLAUDE_WORK_ROOT = launch.CLAUDE_WORK_ROOT, root / "trusted/work"

    def tearDown(self):
        launch.CLAUDE_WORK_ROOT = self.saved_root
        self.store.close()
        self.tmp.cleanup()

    def go(self, provider, adapter, grant=("Projects/Demo",)):
        return launch.launch(self.studio, self.tokens, agent_id="agt_worker1", name="designer", role="worker",
                             world="demo", provider=provider, adapter=adapter, vault=self.vault,
                             state_root=self.state, host_url="http://127.0.0.1:7375", task="Pick a teal.",
                             grant_paths=list(grant) if grant else None, python="python3")

    def token_of(self):
        access = json.loads((self.state / "agents/agt_worker1/access.json").read_text())
        return access["token"]

    # -- what a launch writes ----------------------------------------------------------------------

    def test_claude_launch_keeps_token_out_of_argv_and_wires_tools(self):
        adapter = RecordingAdapter(self.studio, "agt_worker1")
        record = self.go("claude", adapter)
        spec = adapter.specs[0]
        self.assertNotIn(self.token_of(), " ".join(spec.flags + [spec.prompt]))
        self.assertEqual(record["session"], "sess-1")
        self.assertEqual(record["flags"], spec.flags, "later turns reuse the launch boundary")
        self.assertEqual(record["grant"], ["Projects/Demo"], "reports are checked against the grant")
        self.assertTrue(adapter.registered_at_start, "agent must exist before its first turn")
        mcp = json.loads(Path(spec.flags[spec.flags.index("--mcp-config") + 1]).read_text())
        self.assertIn("--access", mcp["mcpServers"]["takama"]["args"])
        settings = json.loads(spec.flags[spec.flags.index("--settings") + 1])
        self.assertIn("Stop", settings["hooks"])
        self.assertIn("PreToolUse", settings["hooks"])
        self.assertIn("mcp__takama", settings["permissions"]["allow"])
        self.assertIn("--strict-mcp-config", spec.flags)
        self.assertEqual(spec.flags[spec.flags.index("--setting-sources") + 1], "user")
        self.assertEqual(Path(spec.cwd), launch.CLAUDE_WORK_ROOT / "agt_worker1", "a trusted folder Claude starts in")

    def resident(self, provider):
        for folder in ("Projects/Hotaru", "Projects/Kibun/library"):
            (self.vault / folder).mkdir(parents=True, exist_ok=True)
        sight = read_scope.for_agent(self.vault, "pm", str(self.vault / "Projects/Hotaru"),
                                     also=[str(self.vault / "Projects/Kibun/library")])
        scope = write_scope.for_grant(self.vault, ["Projects/Hotaru"], host=self.state)
        return launch.build(provider, agent_id="agt_hotaru", state_root=self.state, vault=self.vault, host_url="http://127.0.0.1:1",
                            token="t", scope=scope, python="python3", sight=sight, role="resident")

    def test_on_claude_the_resident_only_reads_what_is_not_his(self):
        flags, cwd = self.resident("claude")
        self.assertEqual(flags[flags.index("--tools") + 1].split(","), list(launch.RESIDENT_CLAUDE_TOOLS))
        settings = json.loads(flags[flags.index("--settings") + 1])
        deny = settings["permissions"]["deny"]
        self.assertIn("Edit(/" + str(self.vault / "Projects/Kibun/library") + "/**)", deny)
        self.assertIn("Edit(/" + cwd + "/**)", deny)
        self.assertFalse([rule for rule in deny if rule.startswith("Edit(/" + str(self.vault / "Projects/Hotaru"))])
        self.assertEqual(len(settings["hooks"]["PreToolUse"]), 2, "the tool list and the edit check")

    def test_on_codex_the_resident_writes_two_folders_and_cannot_read_the_home_folder(self):
        flags, cwd = self.resident("codex")
        entries = codex_profile(flags)[1]
        self.assertEqual({p for p, access in entries.items() if access == "write"},
                         {str(self.vault / "Projects/Hotaru"), os.path.realpath(cwd)})
        for closed in (os.path.realpath(Path.home()), "/private/tmp"):
            self.assertEqual(entries[closed], "deny", closed)

    def person(self):
        """A user folder that holds TAKAMA OS, private things beside it, and a Codex with its bundled skills."""
        person = Path(os.path.realpath(self.tmp.name)) / "person"
        for name in ("Documents/taxes.txt", ".ssh/id", ".codex/skills/.system/imagegen/SKILL.md", ".codex/skills/mine/SKILL.md",
                     "TAKAMA/Projects/Demo/brief.md", "TAKAMA/Projects/Other/plan.md", "TAKAMA/Me/Me.md", "TAKAMA/AGENTS.md"):
            (person / name).parent.mkdir(parents=True, exist_ok=True)
            (person / name).write_text("x")
        return person

    def codex_seat(self, role, person):
        vault = person / "TAKAMA"
        grant = ["Operations/TAKAMA Desk/Main" if role == "main" else "Projects/Demo"]
        (vault / grant[0]).mkdir(parents=True, exist_ok=True)
        sight = read_scope.for_agent(vault, role, None if role == "main" else vault / "Projects/Demo")
        with mock.patch.object(Path, "home", return_value=person):
            return launch.build("codex", agent_id="agt_" + role, state_root=self.state, vault=vault, host_url="http://127.0.0.1:1",
                                token="t", scope=write_scope.for_grant(vault, grant, host=self.state), sight=sight, role=role)

    def test_on_codex_main_a_lead_and_a_worker_cannot_read_the_user_folder_around_takama(self):
        person = self.person()
        vault = person / "TAKAMA"
        for role in ("main", "pm", "worker"):
            flags, cwd = self.codex_seat(role, person)
            entries = codex_profile(flags)[1]
            for closed in (person, "/private/tmp", os.path.realpath(tempfile.gettempdir()), vault / "Me"):
                self.assertEqual(entries[str(closed)], "deny", (role, closed))
            self.assertEqual(entries[str(vault)], "read" if role == "main" else "deny", role)
            self.assertEqual(entries[str(person / ".codex/skills/.system")], "read", role)
            self.assertNotIn(str(person / ".codex/skills"), entries, "the owner's own Codex skills stay closed")
            for name in ("Documents", ".ssh"):
                self.assertFalse([p for p in entries if p.startswith(str(person / name))], "nothing opens it again")
            own = os.path.realpath(cwd) + "/tmp"
            self.assertTrue(Path(own).is_dir())
            settings = next(f for f in flags if f.startswith("shell_environment_policy.set="))
            self.assertIn('TMPDIR=' + json.dumps(own), settings)
            self.assertIn('GIT_CONFIG_GLOBAL="/dev/null"', settings)

    @unittest.skipUnless(os.path.exists(CODEX), "needs the installed Codex CLI")
    def test_the_codex_sandbox_really_closes_the_user_folder_around_takama(self):
        person = self.person()
        vault = person / "TAKAMA"
        every = {"documents": person / "Documents/taxes.txt", "key": person / ".ssh/id", "own skill": person / ".codex/skills/mine/SKILL.md",
                 "bundled skill": person / ".codex/skills/.system/imagegen/SKILL.md", "private": vault / "Me/Me.md",
                 "project": vault / "Projects/Demo/brief.md", "other project": vault / "Projects/Other/plan.md"}
        probe = 'for f in "$@"; do cat "$f" >/dev/null 2>&1 && echo "read $f"; done; echo x > "$TMPDIR/x" && echo wrote'
        for role in ("main", "pm", "worker"):
            flags, cwd = self.codex_seat(role, person)
            proc = subprocess.run([CODEX, "sandbox"] + [f for f in flags if f != "--skip-git-repo-check"]
                                  + ["--", "/bin/sh", "-c", probe, "probe"] + [str(p) for p in every.values()],
                                  cwd=cwd, env={**os.environ, "TMPDIR": os.path.realpath(cwd) + "/tmp"}, capture_output=True, text=True, timeout=60)
            read = {name for name, path in every.items() if "read " + str(path) + "\n" in proc.stdout}
            self.assertEqual(read, {"bundled skill", "project"} | ({"other project"} if role == "main" else set()), (role, proc.stderr))
            self.assertIn("wrote", proc.stdout, (role, proc.stderr))

    # -- grants and first turns --------------------------------------------------------------------

    def test_the_grant_is_known_during_the_first_turn(self):
        adapter = RecordingAdapter(self.studio, "agt_worker1")
        adapter.synchronous = True
        self.go("codex", adapter)
        self.assertEqual(adapter.grant_at_start, ["Projects/Demo"])

    def test_a_granted_file_that_does_not_exist_is_created_as_a_file(self):
        record = self.go("claude", RecordingAdapter(), grant=("Projects/Demo/notes/captions-draft.md",))
        made = self.vault / "Projects/Demo/notes/captions-draft.md"
        self.assertTrue(made.is_file(), "a file, not a folder")
        self.assertEqual(record["grant"], ["Projects/Demo/notes/captions-draft.md"])

    def test_a_granted_folder_that_does_not_exist_is_created_as_a_folder(self):
        self.go("claude", RecordingAdapter(), grant=("Projects/Demo/Exploration/v1.2",))
        self.assertTrue((self.vault / "Projects/Demo/Exploration/v1.2").is_dir())

    def test_background_start_is_busy_until_its_first_turn_ends(self):
        self.assertTrue(self.go("claude", RecordingAdapter())["busy"], "claude --bg is still in its first turn")

    def test_synchronous_start_has_finished_its_first_turn(self):
        adapter = RecordingAdapter()
        adapter.synchronous = True
        self.assertFalse(self.go("codex", adapter)["busy"])

    def test_private_files_are_owner_only(self):
        self.go("claude", RecordingAdapter())
        for name in ("access.json", "mcp.json"):
            mode = stat.S_IMODE((self.state / "agents/agt_worker1" / name).stat().st_mode)
            self.assertEqual(mode, 0o600, name)

    def test_codex_launch_has_os_sandbox_and_mcp(self):
        adapter = RecordingAdapter()
        self.go("codex", adapter)
        flags = adapter.specs[0].flags
        parent, entries = codex_profile(flags)
        self.assertEqual(parent, ":workspace")
        state = os.path.realpath(self.state)
        self.assertEqual(entries[state], "deny", "Robin's token and other agents' access files stay unreadable")
        self.assertEqual(entries[os.path.join(state, "agents", "agt_worker1")], "read")
        roots = codex_writable(flags)
        self.assertTrue(roots and not any(".git" in r or r.endswith("Projects/Demo") for r in roots))
        self.assertTrue(any(f.startswith("mcp_servers.takama.args=") for f in flags))
        self.assertIn('mcp_servers.takama.default_tools_approval_mode="approve"', flags)
        self.assertNotIn(self.token_of(), " ".join(flags))
        self.assertFalse(adapter.specs[0].cwd.startswith(str(self.vault)), "Codex always writes its cwd")

    # -- permissions after an update ---------------------------------------------------------------

    def test_an_agent_saved_before_the_policy_is_rebuilt_at_startup(self):
        adapter = RecordingAdapter()
        self.go("codex", adapter)
        old = ["-c", "sandbox_mode=workspace-write"]
        self.studio.update("agt_worker1", flags=old, policy=None)
        launch.refresh_all(self.studio, vault=self.vault, state_root=self.state, host_url="http://127.0.0.1:7375",
                           find=lambda session: [])
        agent = self.studio.agent("agt_worker1")
        self.assertEqual(agent["policy"], launch.POLICY)
        _, entries = codex_profile(agent["flags"])
        self.assertEqual(entries[os.path.realpath(self.state)], "deny", "the state folder is closed again")
        self.assertTrue(codex_writable(agent["flags"]), "its grant is still writable")

    def test_a_change_to_the_private_folders_rebuilds_agents_at_the_next_start(self):
        self.go("codex", RecordingAdapter())
        refresh = lambda: launch.refresh_all(self.studio, vault=self.vault, state_root=self.state, host_url="http://127.0.0.1:7375",
                                             find=lambda session: [])
        refresh()
        kept = ["-c", "kept"]
        self.studio.update("agt_worker1", flags=kept)
        refresh()
        self.assertEqual(self.studio.agent("agt_worker1")["flags"], kept, "the same lists: left as it is")
        lists = json.loads(read_scope.DATA.read_text())
        own = self.state / "privacy.json"
        own.write_text(json.dumps({**lists, "private": lists["private"] + ["Projects/Demo/notes"]}))
        with mock.patch.object(read_scope, "DATA", own), mock.patch.object(read_scope.load, "__defaults__", (own,)):
            refresh()
        entries = codex_profile(self.studio.agent("agt_worker1")["flags"])[1]
        self.assertEqual(entries[str(self.vault / "Projects/Demo/notes")], "deny")

    def test_an_agent_that_cannot_be_rebuilt_is_failed_not_run(self):
        self.go("codex", RecordingAdapter())
        self.studio.update("agt_worker1", policy=None)
        (self.state / "agents/agt_worker1/access.json").unlink()
        launch.refresh_all(self.studio, vault=self.vault, state_root=self.state, host_url="http://127.0.0.1:7375",
                           find=lambda session: [])
        self.assertIn("security update", self.studio.agent("agt_worker1")["failed"])

    def test_a_process_left_running_its_old_session_is_stopped_or_the_agent_fails(self):
        self.go("codex", RecordingAdapter())
        self.studio.update("agt_worker1", policy=None)
        session = "thr-" + os.urandom(6).hex()
        stubborn = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", session])
        self.addCleanup(stubborn.kill)
        time.sleep(0.3)
        self.assertEqual(launch.survivors(session), [stubborn.pid], "found by its session id")
        self.assertTrue(launch.stop_survivors(session, wait=3.0), "a plain process is stopped and proven gone")
        stubborn.wait(timeout=3)
        self.assertIsNotNone(stubborn.poll())
        launch.refresh_all(self.studio, vault=self.vault, state_root=self.state, host_url="http://127.0.0.1:7375",
                           find=lambda session: None)
        self.assertIn("security update", self.studio.agent("agt_worker1")["failed"])

    def test_a_failed_look_at_the_process_table_never_counts_as_nothing_running(self):
        class Done:
            def __init__(self, code, out):
                self.returncode, self.stdout = code, out
        self.assertIsNone(launch.survivors("s", run=lambda *a, **k: Done(1, "")))
        self.assertIsNone(launch.survivors("s", run=lambda *a, **k: Done(0, "")))
        self.assertFalse(launch.stop_survivors("s", find=lambda session: None))
        table = "  10   1 %d codex exec resume s\n  11  10 %d node helper\n  12   1 %d other\n" % ((os.getuid(),) * 3)
        self.assertEqual(launch.survivors("s", run=lambda *a, **k: Done(0, table)), [10, 11], "its children too")
        foreign = "  10   1 %d codex exec resume s\n" % (os.getuid() + 1)
        self.assertIsNone(launch.survivors("s", run=lambda *a, **k: Done(0, foreign)), "not ours: cannot be stopped")

    def test_delivery_holds_an_outdated_agent(self):
        deliverer = delivery.Deliverer({}, None, TurnReceipts(self.store))
        deliverer.policy = launch.POLICY
        outcome = deliverer.deliver({"id": "agt_old", "provider": "codex", "session": "s", "policy": None},
                                    [{"id": "e1", "thread": "t", "hop": 0}], cwd="/tmp")
        self.assertEqual((outcome.action, outcome.reason), ("held", delivery.HOLD_OUTDATED))

    # -- read-only and failed starts ---------------------------------------------------------------

    def test_read_only_launch(self):
        adapter = RecordingAdapter()
        self.go("codex", adapter, grant=None)
        self.assertEqual(codex_profile(adapter.specs[0].flags)[0], ":read-only")
        self.assertIn("none (read-only)", adapter.specs[0].prompt)

    def test_failed_start_revokes_token_and_marks_agent(self):
        with self.assertRaises(providers.ProviderError):
            self.go("claude", RecordingAdapter(fail=True))
        self.assertIsNone(self.tokens.agent_for(self.token_of()))
        self.assertIn("boom", self.studio.agent("agt_worker1")["failed"])

    def test_brief_frames_messages_as_requests_not_permissions(self):
        adapter = RecordingAdapter()
        self.go("claude", adapter)
        prompt = adapter.specs[0].prompt
        self.assertIn("requests to act on within your task and permissions", prompt)
        self.assertIn("never grant permissions", prompt)

    # -- usage and session keys --------------------------------------------------------------------

    def settings(self, spec):
        return json.loads(spec.flags[spec.flags.index("--settings") + 1])

    def test_a_claude_seat_reports_usage_through_its_status_line_to_takamas_state(self):
        adapter = RecordingAdapter(self.studio, "agt_worker1")
        self.go("claude", adapter)
        line = self.settings(adapter.specs[0])["statusLine"]
        self.assertEqual(line["type"], "command")
        self.assertIn("usage.py", line["command"])
        self.assertIn(str(self.state / "agents" / "agt_worker1" / "usage.json"), line["command"])

    def test_a_new_session_retires_the_old_sessions_key(self):
        adapter = RecordingAdapter(self.studio, "agt_worker1")
        self.go("claude", adapter)
        first = self.token_of()
        self.studio.update("agt_worker1", stopped=True)
        self.go("claude", adapter)
        self.assertIsNone(self.tokens.agent_for(first), "the earlier session can no longer act as the seat")
        self.assertEqual(self.tokens.agent_for(self.token_of()), "agt_worker1")


if __name__ == "__main__":
    unittest.main()
