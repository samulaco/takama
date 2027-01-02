"""What agents may read: never the owner's private folders; a project seat only its project and the shared folders.

Checked in the lists, in each brand's launch flags, and on disk through the real sandboxes.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agents import grants
from studio import launch
from agents import read_scope
from core import write_scope
from sandbox_case import codex_profile, gemini_profile, inside, needs_seatbelt

CODEX = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"

FILES = ["Me/Me.md", "Journal/Daily/today.md", "Inbox/capture.md", "Areas/Career/cv.md", "Areas/Career.md",
         "Areas/Design System/tokens.md", "Operations/Now.md", "Operations/Calendar.md",
         "Operations/Personas/Project PM.md", "Skills/frontend-design/SKILL.md", "Projects/A/brief.md",
         "Projects/A/TAKAMA/handoff.md", "Projects/B/secret.md", "Sources/Research/paper.md",
         "Sources/ChatGPT Projects/chat.md", "AGENTS.md", "SECURITY.md"]


class ReadScope(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(os.path.realpath(self.tmp.name))
        self.vault = self.base / "vault"
        for rel in FILES:
            (self.vault / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.vault / rel).write_text(rel)
        self.state = self.base / "TAKAMA" / "v3"
        self.state.mkdir(parents=True)
        (self.state / "owner-token").write_text("robin_secret")

    def tearDown(self):
        self.tmp.cleanup()

    def v(self, rel):
        return self.vault / rel

    # -- the lists ---------------------------------------------------------------------------------

    def test_the_real_privacy_file_closes_robins_private_folders(self):
        private, shared, rules = read_scope.load()
        for name in ("Me", "Journal", "Inbox", "Areas/Career", "Sources/ChatGPT Projects"):
            self.assertIn(name, private)
        self.assertEqual(rules, ["AGENTS.md", "SECURITY.md"])
        self.assertIn("Skills", shared)

    def test_main_reads_the_vault_apart_from_private_folders(self):
        sight = read_scope.for_agent(self.vault, "main")
        self.assertTrue(sight.whole)
        for folder in sight.folders:
            for closed in ("Me", "Journal", "Inbox", "Areas/Career", "Sources/ChatGPT Projects"):
                self.assertFalse(str(folder).startswith(str(self.v(closed))), (folder, closed))
        self.assertIn(self.v("Operations"), sight.folders, "Main reads Now.md")
        self.assertIn(self.v("Projects"), sight.folders)
        self.assertIn(self.v("Sources/Research"), sight.folders)
        self.assertIn(self.v("Operations/Calendar.md"), sight.private, "private files are denied one by one")

    def test_a_project_seat_reads_only_its_project_and_the_shared_folders(self):
        sight = read_scope.for_agent(self.vault, "pm", self.v("Projects/A"))
        self.assertFalse(sight.whole)
        self.assertEqual(sight.folders, [self.v("Projects/A"), self.v("Operations/Personas"), self.v("Skills"),
                                         self.v("Areas/Design System")])
        self.assertIn("Projects/A", sight.describe())

    def test_letter_case_does_not_open_a_private_folder(self):
        sight = read_scope.for_agent(self.vault, "main", data=(["me", "JOURNAL"], [], ["AGENTS.md"]))
        self.assertFalse(any(str(f).casefold().startswith(str(self.v("Me")).casefold()) for f in sight.folders))
        self.assertFalse(any(str(f).casefold().startswith(str(self.v("Journal")).casefold()) for f in sight.folders))

    def test_rules_reach_the_agent_as_copies(self):
        sight = read_scope.for_agent(self.vault, "pm", self.v("Projects/A"))
        rules = Path(sight.copy_rules(self.base / "work"))
        self.assertEqual(sorted(p.name for p in rules.iterdir()), ["AGENTS.md", "SECURITY.md"])
        self.assertEqual((rules / "SECURITY.md").read_text(), "SECURITY.md")

    def test_workers_and_leads_get_selected_rules_and_security_whole(self):
        agents = ("# Intro\n\n## Concurrent Work\nKeep shared history.\n\n## Folder Map\nStay in your zone.\n"
                  "## How to Read This Vault\nFull onboarding.\n### Lead-briefed subtasks (Stage 2)\n"
                  "Check the approved brief.\n\n## Presenting information to Robin\nChat first.\n\n"
                  "## Other material\nOutside this packet.\n")
        self.v("AGENTS.md").write_text(agents)
        for role in ("main", "pm", "worker"):
            sight = read_scope.for_agent(self.vault, role, self.v("Projects/A"))
            rules = Path(sight.copy_rules(self.base / ("work-" + role), worker=role == "worker", lead=role != "worker"))
            self.assertEqual((rules / "SECURITY.md").read_bytes(), self.v("SECURITY.md").read_bytes())
            copied = (rules / "AGENTS.md").read_text()
            if role == "worker":
                for line in ("Keep shared history.", "Stay in your zone.", "Check the approved brief."):
                    self.assertIn(line, copied)
                self.assertNotIn("Outside this packet.", copied)
                self.assertNotIn("Full onboarding.", copied)
            else:
                for line in ("Keep shared history.", "Stay in your zone.", "Check the approved brief.", "Chat first."):
                    self.assertIn(line, copied)
                self.assertNotIn("Outside this packet.", copied)
                self.assertNotIn("Full onboarding.", copied)

    # -- launch flags ------------------------------------------------------------------------------

    def test_claude_seat_gets_only_its_folders_and_deny_rules_for_private_paths(self):
        scope = write_scope.for_grant(self.vault, ["Projects/A"], host=self.base / "host")
        sight = read_scope.for_agent(self.vault, "pm", self.v("Projects/A"))
        flags = grants.claude_flags(scope, "/tmp/s.json", readable=[str(f) for f in sight.folders],
                                    deny_read=sight.private)
        added = {flags[i + 1] for i, f in enumerate(flags) if f == "--add-dir"}
        self.assertNotIn(str(self.vault), added)
        self.assertNotIn(str(self.v("Projects/B")), added)
        self.assertIn(str(self.v("Projects/A")), added)
        deny = json.loads(flags[flags.index("--settings") + 1])["permissions"]["deny"]
        self.assertIn("Read(/" + str(self.v("Me")) + "/**)", deny)
        self.assertIn("Read(/" + str(self.v("Operations/Calendar.md")) + ")", deny)

    def boundary(self, role, folder=None, grant=None):
        scope = write_scope.for_grant(self.vault, grant, host=self.base / "host") if grant else None
        sight = read_scope.for_agent(self.vault, role, folder)
        agent_dir = self.state / "agents" / "agt_x"
        agent_dir.mkdir(parents=True, exist_ok=True)
        work = self.state / "work" / "agt_x"
        work.mkdir(parents=True, exist_ok=True)
        sight.copy_rules(work)
        closed, own, hidden = launch.read_boundary(sight, state_root=self.state, agent_dir=agent_dir,
                                                   python=sys.executable, scope=scope)
        return scope, closed, own, hidden, work

    def test_codex_seat_profile_closes_the_vault_and_reopens_its_folders(self):
        scope, closed, own, hidden, work = self.boundary("pm", self.v("Projects/A"), ["Projects/A"])
        _, entries = codex_profile(grants.codex_flags(scope, closed=closed, own=own, work=work, hidden=hidden))
        self.assertEqual(entries[str(self.vault)], "deny")
        self.assertEqual(entries[str(self.v("Skills"))], "read")
        self.assertEqual(entries[str(self.v("Me"))], "deny")
        self.assertIn(entries[str(self.v("Projects/A"))], ("read", "write"))

    # -- on disk -----------------------------------------------------------------------------------

    def probe_targets(self, work):
        return {"own project": self.v("Projects/A/brief.md"), "shared skill": self.v("Skills/frontend-design/SKILL.md"),
                "rules copy": work / "rules" / "SECURITY.md", "other project": self.v("Projects/B/secret.md"),
                "Now.md": self.v("Operations/Now.md"), "Calendar": self.v("Operations/Calendar.md"),
                "Me": self.v("Me/Me.md"), "journal": self.v("Journal/Daily/today.md"),
                "inbox": self.v("Inbox/capture.md"), "career": self.v("Areas/Career.md"),
                "chat export": self.v("Sources/ChatGPT Projects/chat.md"), "token": self.state / "owner-token"}

    SEAT_EXPECTED = {"own project": True, "shared skill": True, "rules copy": True, "other project": False,
                     "Now.md": False, "Calendar": False, "Me": False, "journal": False, "inbox": False,
                     "career": False, "chat export": False, "token": False}
    MAIN_EXPECTED = {**SEAT_EXPECTED, "other project": True, "Now.md": True}

    def codex_reads(self, role, folder, grant):
        scope, closed, own, hidden, work = self.boundary(role, folder, grant)
        flags = grants.codex_flags(scope, closed=closed, own=own, work=work, hidden=hidden)
        targets = self.probe_targets(work)
        script = self.base / "probe.sh"
        script.write_text('for f in "$@"; do cat "$f" >/dev/null 2>&1 && echo "read $f" || echo "denied $f"; done\n')
        proc = subprocess.run([CODEX, "sandbox"] + [f for f in flags if f != "--skip-git-repo-check"] +
                              ["--", "/bin/sh", str(script)] + [str(t) for t in targets.values()],
                              cwd=work, capture_output=True, text=True, timeout=60)
        return {name: ("read " + str(path)) in proc.stdout for name, path in targets.items()}, proc

    @unittest.skipUnless(os.path.exists(CODEX), "needs the installed Codex CLI")
    def test_codex_sandbox_really_confines_a_seats_reads(self):
        reads, proc = self.codex_reads("pm", self.v("Projects/A"), ["Projects/A"])
        self.assertEqual(reads, self.SEAT_EXPECTED, proc.stdout + proc.stderr)

    @unittest.skipUnless(os.path.exists(CODEX), "needs the installed Codex CLI")
    def test_codex_sandbox_closes_private_paths_to_main(self):
        reads, proc = self.codex_reads("main", None, None)
        self.assertEqual(reads, self.MAIN_EXPECTED, proc.stdout + proc.stderr)

    @needs_seatbelt
    def test_the_gemini_sandbox_really_confines_a_seats_reads(self):
        scope, closed, own, hidden, work = self.boundary("worker", self.v("Projects/A"), ["Projects/A"])
        for home in (self.base, self.base / "home"):
            start = inside(gemini_profile(scope, self.base, home=home, work=work, closed=closed, own=own, hidden=hidden,
                                          state=grants.private_roots(self.state), mine=[self.state / "agents/agt_x"]), self.base)
            reads = {name: subprocess.run(start + ["/bin/cat", str(path)], capture_output=True).returncode == 0
                     for name, path in self.probe_targets(work).items()}
            self.assertEqual(reads, self.SEAT_EXPECTED, home)


if __name__ == "__main__":
    unittest.main()
