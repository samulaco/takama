"""Grant compilation and the Claude scope hook, against a throwaway vault."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agents import grants
import scope_hook
from core import write_scope
from sandbox_case import OUT_OF_ITS_TEMP, codex_profile, codex_writable, gemini_profile, inside, needs_seatbelt

CODEX = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"


def build_vault(root):
    for folder in ("Projects/Demo/notes", "Projects/Demo/.git", "Inbox", "Decisions", "Me"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    (root / "SECURITY.md").write_text("rules")
    return root


# -- compiling a grant -----------------------------------------------------------------------------

class GrantCompilation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = build_vault(Path(os.path.realpath(self.tmp.name)) / "vault")
        self.host = Path(self.tmp.name) / "host"
        self.host.mkdir()
        self.scope = write_scope.for_grant(self.vault, ["Projects/Demo"], host=self.host)

    def tearDown(self):
        self.tmp.cleanup()

    def test_protected_subfolder_is_carved_out_of_codex_roots(self):
        flags = grants.codex_flags(self.scope)
        self.assertIn('default_permissions="takama"', flags)
        self.assertEqual(codex_profile(flags)[0], ":workspace")
        roots = codex_writable(flags)
        self.assertIn(str(self.vault / "Projects/Demo/notes"), roots)
        self.assertFalse(any(r.endswith("Projects/Demo") for r in roots), "whole folder would expose .git/")
        self.assertFalse(any(".git" in r for r in roots))

    def test_a_closed_name_in_another_case_is_carved_out_too(self):
        project = self.vault / "Projects/Upper"
        (project / ".GIT").mkdir(parents=True)
        (project / "work").mkdir()
        scope = write_scope.for_grant(self.vault, ["Projects/Upper"], host=self.host)
        self.assertNotIn(project, scope.roots, "the whole project would expose .GIT")
        self.assertIn(project / "work", scope.roots)
        self.assertFalse(any(".git" in str(r).casefold() for r in scope.roots))

    def test_whole_vault_grant_carves_protected_documents(self):
        scope = write_scope.for_grant(self.vault, [""], host=self.host)
        roots = codex_writable(grants.codex_flags(scope))
        self.assertIn(str(self.vault / "Inbox"), roots)
        for protected in ("Decisions", "Me", "SECURITY.md"):
            self.assertFalse(any(r == str(self.vault / protected) or r.startswith(str(self.vault / protected) + "/")
                                 for r in roots), protected)
        self.assertNotIn(str(self.vault), roots)

    def test_readonly_grants(self):
        flags = grants.codex_flags(None)
        self.assertEqual(codex_profile(flags), (":read-only", {}))
        self.assertFalse(any("sandbox_mode" in f for f in flags), "legacy sandbox settings disable profiles")
        self.assertIn("dontAsk", grants.claude_flags(None, "unused"))
        flags = grants.claude_flags(None, "unused")
        self.assertNotIn("hooks", json.loads(flags[flags.index("--settings") + 1]))

    def test_claude_settings_merge_keeps_scope_hook_and_extra_hooks(self):
        extra = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "signal"}]}]},
                 "permissions": {"allow": ["mcp__takama__*"]}}
        flags = grants.claude_flags(self.scope, "/tmp/s.json", python="python3", readable=[str(self.vault)],
                                    settings=extra)
        settings = json.loads(flags[flags.index("--settings") + 1])
        self.assertIn("PreToolUse", settings["hooks"])
        self.assertIn("Stop", settings["hooks"])
        self.assertEqual(settings["permissions"]["allow"], ["mcp__takama__*"])
        self.assertIn(str(self.vault), [flags[i + 1] for i, f in enumerate(flags) if f == "--add-dir"])
        self.assertNotIn("PreToolUse", extra["hooks"], "caller's settings are not mutated")

    def test_claude_flags_restrict_and_install_hook(self):
        flags = grants.claude_flags(self.scope, "/tmp/scope.json", python="python3")
        self.assertIn("--restricted", flags)
        settings = json.loads(flags[flags.index("--settings") + 1])
        command = settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        self.assertIn("scope_hook.py", command)
        self.assertTrue(command.endswith("/tmp/scope.json || exit 2"), "a check that cannot run refuses the edit")

    def test_a_locked_folder_carries_its_own_edit_rule(self):
        reads, inside = self.vault / "Inbox", self.vault / "Projects/Demo/notes"
        flags = grants.claude_flags(self.scope, "/scope.json", locked=[reads, inside, self.vault / "Projects"])
        deny = json.loads(flags[flags.index("--settings") + 1])["permissions"]["deny"]
        self.assertEqual(deny, ["Edit(/" + str(reads) + "/**)"], "never a folder that holds or lies in its grant")

    def test_claude_is_not_sent_the_vaults_git_status(self):
        for scope in (self.scope, None):
            flags = grants.claude_flags(scope, "/scope.json")
            self.assertIs(json.loads(flags[flags.index("--settings") + 1])["includeGitInstructions"], False)

    def test_an_edit_check_that_cannot_run_refuses_the_edit(self):
        flags = grants.claude_flags(self.scope, "/scope.json", python="/no/such/python")
        command = json.loads(flags[flags.index("--settings") + 1])["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        self.assertEqual(subprocess.run(["/bin/sh", "-c", command], capture_output=True).returncode, 2)

    def test_only_tools_refuses_everything_else(self):
        flags, hook = grants.only_tools(("Read", "Write"))
        self.assertEqual(flags, ["--tools", "Read,Write"])
        for name in ("Read", "Write", "mcp__takama__post"):
            self.assertIsNone(re.search(hook["matcher"], name), name)
        for name in ("Bash", "Agent", "EnterWorktree", "ReadMore", "mcp__claude-artifacts__publish_files", "mcp__takama2__x"):
            self.assertIsNotNone(re.search(hook["matcher"], name), name)
        self.assertEqual(subprocess.run(["/bin/sh", "-c", hook["hooks"][0]["command"]], capture_output=True).returncode, 2)

    def test_a_program_in_the_closed_home_is_reopened_with_its_links(self):
        home = Path(os.path.realpath(self.tmp.name)) / "home"
        release = home / "packages/releases/1/bin"
        release.mkdir(parents=True)
        (release / "codex").write_text("")
        (home / "packages/current").symlink_to("releases/1")
        (home / "bin").mkdir()
        (home / "bin/codex").symlink_to(home / "packages/current/bin/codex")
        closed, own, flags = grants.codex_indoors(home, "/work/tmp", str(home / "bin/codex"), which=lambda name: "/usr/bin/" + name)
        self.assertEqual(own, [str(home / "bin"), str(home / "packages"), str(release / "codex")])
        self.assertEqual(closed[:2], [str(home), "/private/tmp"])
        self.assertIn('TMPDIR="/work/tmp"', flags[1])
        (home / "loose").symlink_to(release / "codex")
        own = grants.codex_indoors(home, "/work/tmp", str(home / "loose"), which=lambda name: None)[1]
        self.assertNotIn(str(home), own, "a link lying in the home folder itself never reopens it")

    def test_npms_codex_in_the_closed_home_is_reopened_with_the_program_beside_it(self):
        home = Path(os.path.realpath(self.tmp.name)) / "home"
        packages = home / ".local/lib/node_modules/@openai"
        (packages / "codex/bin").mkdir(parents=True)
        (packages / "codex/bin/codex.js").write_text("")
        (home / ".local/bin").mkdir()
        (home / ".local/bin/codex").symlink_to("../lib/node_modules/@openai/codex/bin/codex.js")
        own = grants.codex_indoors(home, "/work/tmp", str(home / ".local/bin/codex"), which=lambda name: None)[1]
        self.assertEqual(own, [str(home / ".local/bin"), str(packages / "codex/bin/codex.js"), str(packages)])

    def test_only_codexs_bundled_skills_are_named_and_never_through_a_link(self):
        home = Path(os.path.realpath(self.tmp.name)) / "home"
        self.assertEqual(grants.codex_skills(home), [])
        (home / "elsewhere").mkdir(parents=True)
        (home / ".codex/skills").mkdir(parents=True)
        (home / grants.CODEX_SKILLS).symlink_to(home / "elsewhere")
        self.assertEqual(grants.codex_skills(home), [])
        (home / grants.CODEX_SKILLS).unlink()
        (home / grants.CODEX_SKILLS).mkdir()
        self.assertEqual(grants.codex_skills(home), [str(home / grants.CODEX_SKILLS)])

    def test_work_dir_is_outside_the_vault(self):
        path = grants.work_dir(Path(self.tmp.name) / "state", "agt_worker")
        self.assertFalse(Path(path).resolve().is_relative_to(self.vault) if hasattr(Path, "is_relative_to")
                         else str(Path(path).resolve()).startswith(str(self.vault)))

    # -- the Claude scope hook ---------------------------------------------------------------------

    def hook(self, tool, path):
        scope_file = grants.write_scope_file(Path(self.tmp.name) / "scope.json", self.scope)
        return scope_hook.decide(scope_file, {"tool_name": tool, "tool_input": {"file_path": str(path)}})

    def test_hook_allows_inside_and_denies_outside_and_protected(self):
        self.assertEqual(self.hook("Write", self.vault / "Projects/Demo/notes/a.md")[0], "allow")
        self.assertEqual(self.hook("Write", self.vault / "Inbox/a.md")[0], "deny")
        self.assertEqual(self.hook("Edit", self.vault / "Projects/Demo/.git/config")[0], "deny")
        for name in (".mcp.json", ".claude/settings.json", ".env.local", ".MCP.json"):
            self.assertEqual(self.hook("Write", self.vault / "Projects/Demo/notes" / name)[0], "deny", name)
        self.assertEqual(self.hook("Write", self.vault / "Decisions/new.md")[0], "deny")
        self.assertEqual(self.hook("Write", self.vault / "SECURITY.md")[0], "deny")

    def test_hook_fails_closed_without_scope_file(self):
        self.assertEqual(scope_hook.decide("/nonexistent/scope.json", {"tool_name": "Write",
                                                                      "tool_input": {"file_path": "/x"}})[0], "deny")

    def test_hook_runs_as_a_script_and_prints_claude_hook_json(self):
        scope_file = grants.write_scope_file(Path(self.tmp.name) / "scope.json", self.scope)
        request = json.dumps({"tool_name": "Write", "tool_input": {"file_path": str(self.vault / "Inbox/x.md")}})
        proc = subprocess.run([sys.executable, str(grants.ROOT / "scope_hook.py"), scope_file],
                              input=request, capture_output=True, text=True, timeout=30)
        out = json.loads(proc.stdout)["hookSpecificOutput"]
        self.assertEqual((out["hookEventName"], out["permissionDecision"]), ("PreToolUse", "deny"))

    # -- TAKAMA's own folder -----------------------------------------------------------------------

    def _state(self):
        """A TAKAMA state folder with the owner's token, this agent's access file and another's."""
        base = Path(os.path.realpath(self.tmp.name))
        state = base / "TAKAMA" / "v3"
        for name in ("agents/agt_me", "agents/agt_other", "work/agt_me"):
            (state / name).mkdir(parents=True, exist_ok=True)
        (state / "owner-token").write_text("robin_secret")
        (state / "agents/agt_me/access.json").write_text("mine")
        (state / "agents/agt_other/access.json").write_text("theirs")
        return state

    def test_private_roots_close_the_whole_takama_folder(self):
        state = self._state()
        self.assertEqual(grants.private_roots(state), [str(state.parent)])
        self.assertEqual(grants.private_roots(Path(self.tmp.name) / "elsewhere"),
                         [os.path.realpath(Path(self.tmp.name) / "elsewhere")])

    def test_codex_profile_closes_takama_state_and_reopens_own_folders(self):
        state = self._state()
        flags = grants.codex_flags(self.scope, closed=grants.private_roots(state), own=[state / "agents/agt_me"],
                                   work=state / "work/agt_me")
        _, entries = codex_profile(flags)
        self.assertEqual(entries[str(state.parent)], "deny")
        self.assertEqual(entries[str(state / "agents/agt_me")], "read")
        self.assertEqual(entries[str(state / "work/agt_me")], "write")
        readonly = codex_profile(grants.codex_flags(None, closed=[state], work=state / "work/agt_me"))[1]
        self.assertEqual(readonly[str(state / "work/agt_me")], "read")

    @unittest.skipUnless(os.path.exists(CODEX), "needs the installed Codex CLI")
    def test_codex_sandbox_really_hides_robins_token(self):
        state = self._state()
        flags = grants.codex_flags(self.scope, closed=grants.private_roots(state), own=[state / "agents/agt_me"],
                                   work=state / "work/agt_me")
        script = Path(os.path.realpath(self.tmp.name)) / "probe.sh"
        script.write_text('for f in "$@"; do cat "$f" >/dev/null 2>&1 && echo "read $f" || echo "denied $f"; done\n'
                          'echo x > "' + str(self.vault / "Projects/Demo/notes/ok.txt") + '" 2>/dev/null && echo wrote\n')
        proc = subprocess.run([CODEX, "sandbox"] + [f for f in flags if f != "--skip-git-repo-check"] +
                              ["--", "/bin/sh", str(script), str(state / "owner-token"),
                               str(state / "agents/agt_other/access.json"), str(state / "agents/agt_me/access.json")],
                              cwd=state / "work/agt_me", capture_output=True, text=True, timeout=60)
        self.assertIn("denied " + str(state / "owner-token"), proc.stdout, proc.stderr)
        self.assertIn("denied " + str(state / "agents/agt_other/access.json"), proc.stdout)
        self.assertIn("read " + str(state / "agents/agt_me/access.json"), proc.stdout)
        self.assertIn("wrote", proc.stdout)

    @needs_seatbelt
    def test_a_gemini_seat_cannot_read_the_owners_token_or_another_seats_access(self):
        base, state = Path(os.path.realpath(self.tmp.name)), self._state()
        text = gemini_profile(self.scope, base, home=base, closed=grants.private_roots(state),
                              own=[state / "agents/agt_me", self.vault / "Projects/Demo"])
        run = lambda *command: subprocess.run(inside(text, base) + list(map(str, command)), capture_output=True).returncode == 0
        (self.vault / "Projects/Demo/notes/a.md").write_text("mine to read")
        self.assertEqual({"token": run("/bin/cat", state / "owner-token"),
                          "other": run("/bin/cat", state / "agents/agt_other/access.json"),
                          "own": run("/bin/cat", state / "agents/agt_me/access.json"),
                          "project": run("/bin/cat", self.vault / "Projects/Demo/notes/a.md"),
                          "the owner's home": run("/bin/cat", self.vault / "SECURITY.md"),
                          "listing the state": run("/bin/ls", state)},
                         {"token": False, "other": False, "own": True, "project": True, "the owner's home": False,
                          "listing the state": False})

    def test_a_path_that_cannot_be_quoted_never_reaches_a_sandbox_profile(self):
        self.assertRaises(ValueError, gemini_profile, None, "/base", work='/a"b')


# -- what Gemini writes ----------------------------------------------------------------------------

class GeminiWrites(unittest.TestCase):
    """What a Gemini seat may write: its grant, its own temp folder and the program's own records."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=OUT_OF_ITS_TEMP)
        self.base = Path(os.path.realpath(self.tmp.name))
        self.vault = build_vault(self.base / "vault")
        self.work = self.base / "home/Library/Caches/work"
        for folder in ("host", self.work, "tmp", "home/.gemini/antigravity-cli/conversations"):
            (self.base / folder).mkdir(parents=True)
        self.scope = write_scope.for_grant(self.vault, ["Projects/Demo"], host=self.base / "host")

    def tearDown(self):
        self.tmp.cleanup()

    @needs_seatbelt
    def test_the_sandbox_really_confines_writes(self):
        gemini = self.base / "home/.gemini"
        targets = {"grant": self.vault / "Projects/Demo/notes/ok.txt", "temp": self.base / "tmp/ok.txt",
                   "conversations": gemini / "antigravity-cli/conversations/ok.json",
                   "another folder": self.vault / "Inbox/no.txt", "git": self.vault / "Projects/Demo/.git/no.txt",
                   "work folder": self.work / "no.txt", "its settings": gemini / "antigravity-cli/settings.json",
                   "its tool servers": gemini / "antigravity-cli/mcp_config.json"}
        start = inside(gemini_profile(self.scope, self.base, work=self.work), self.base)
        for target in targets.values():
            subprocess.run(start + ["/bin/sh", "-c", 'echo x > "$0"', str(target)], capture_output=True)
        self.assertEqual({name for name, target in targets.items() if target.exists()}, {"grant", "temp", "conversations"})


# -- conversation files ----------------------------------------------------------------------------

class ConversationFilesAreReadOnly(unittest.TestCase):
    """Only the host writes a project's TAKAMA/threads; an agent still writes the rest of the project."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=OUT_OF_ITS_TEMP)
        self.base = Path(os.path.realpath(self.tmp.name))
        self.vault = build_vault(self.base / "vault")
        self.project = self.vault / "Projects/Demo"
        (self.project / "TAKAMA/threads").mkdir(parents=True)
        (self.project / "TAKAMA/threads/2026-10-27 - room.md").write_text("Robin said this")
        (self.project / "TAKAMA/handoff.md").write_text("state")
        self.host = self.base / "host"
        self.host.mkdir()
        self.scope = write_scope.for_grant(self.vault, ["Projects/Demo"], host=self.host)

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_project_stays_one_root_with_its_threads_read_only(self):
        self.assertNotIn(self.project, self.scope.roots, ".git still splits this project")
        self.assertIn(self.project / "TAKAMA/threads", self.scope.read_only())
        self.assertEqual(self.scope.tier(self.project / "TAKAMA/threads/2026-10-27 - room.md"), "never")
        self.assertEqual(self.scope.tier(self.project / "takama/THREADS/x.md"), "never", "letter case")
        self.assertTrue(self.scope.check(self.project / "TAKAMA/handoff.md")[0])
        self.assertFalse(self.scope.check(self.project / "TAKAMA/threads/new.md")[0])

    def test_a_project_without_closed_names_is_not_split_by_its_threads(self):
        plain = self.vault / "Projects/Plain"
        (plain / "TAKAMA/threads").mkdir(parents=True)
        scope = write_scope.for_grant(self.vault, ["Projects/Plain"], host=self.host)
        self.assertEqual(scope.roots, [plain], "a PM can still create files anywhere in its project")
        self.assertEqual(scope.read_only(), [plain / "TAKAMA/threads"])

    def test_claude_edit_hook_refuses_the_conversation_files(self):
        scope_file = grants.write_scope_file(self.base / "scope.json", self.scope)
        decide = lambda path: scope_hook.decide(scope_file, {"tool_name": "Write", "tool_input": {"file_path": str(path)}})[0]
        self.assertEqual(decide(self.project / "TAKAMA/threads/2026-10-27 - room.md"), "deny")
        self.assertEqual(decide(self.project / "TAKAMA/handoff.md"), "allow")

    def test_codex_profile_marks_the_threads_read_only(self):
        _, entries = codex_profile(grants.codex_flags(self.scope))
        self.assertEqual(entries[str(self.project / "TAKAMA/threads")], "read")

    def writes(self, run):
        targets = {"thread": self.project / "TAKAMA/threads/2026-10-27 - room.md",
                   "new thread": self.project / "TAKAMA/threads/forged.md",
                   "handoff": self.project / "TAKAMA/handoff.md", "notes": self.project / "notes/n.md"}
        (self.base / "w.sh").write_text('echo changed >> "$1"\n')
        result = {}
        for name, target in targets.items():
            before = target.read_text() if target.exists() else None
            run(target)
            result[name] = (target.read_text() if target.exists() else None) != before
        return result

    EXPECTED = {"thread": False, "new thread": False, "handoff": True, "notes": True}

    @unittest.skipUnless(os.path.exists(CODEX), "needs the installed Codex CLI")
    def test_codex_sandbox_really_keeps_the_threads_read_only(self):
        flags = [f for f in grants.codex_flags(self.scope, work=self.base) if f != "--skip-git-repo-check"]
        run = lambda target: subprocess.run([CODEX, "sandbox"] + flags + ["--", "/bin/sh", str(self.base / "w.sh"),
                                                                        str(target)], cwd=self.base,
                                            capture_output=True, timeout=60)
        self.assertEqual(self.writes(run), self.EXPECTED)

    @needs_seatbelt
    def test_the_gemini_sandbox_really_keeps_the_threads_read_only(self):
        start = inside(gemini_profile(self.scope, self.base), self.base)
        run = lambda target: subprocess.run(start + ["/bin/sh", str(self.base / "w.sh"), str(target)], capture_output=True)
        self.assertEqual(self.writes(run), self.EXPECTED)


if __name__ == "__main__":
    unittest.main()
