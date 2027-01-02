"""Starting Main and opening projects, through the owner's routes.

The provider adapters are fakes; ``launch.launch`` runs for real against them.
"""
import json
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from agents import delivery
import host as host_mod
from studio import studio as studio_mod
from core import threads
from core.coordination_store import CoordinationStore
from core.turns import TurnReceipts
from host_case import AnyHost, RecordingProvider, fake_mailroom


class _HostCase(AnyHost):
    """An empty vault, a fake Claude and Codex, and HTTP helpers. No tests of its own."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.vault = root / "vault"
        self.vault.mkdir()
        self.state_root = root / "state"
        self.state_root.mkdir()
        self.use_work_root(root / "trusted-work")
        self.store = CoordinationStore(self.state_root / "store")
        self.mail = fake_mailroom()
        deliverer = delivery.Deliverer({}, None, TurnReceipts(self.store))
        self.studio = studio_mod.Studio(self.store, threads.ThreadBook(self.store), self.mail, deliverer,
                                        vault=self.vault)
        self.claude = RecordingProvider("sess-claude")
        self.codex = RecordingProvider("sess-codex")
        self.tokens = host_mod.Tokens(self.store)
        self.host = host_mod.Host(self.studio, self.tokens, adapters={"claude": self.claude, "codex": self.codex},
                                  vault=self.vault, state_root=self.state_root)
        self.serve()
        self.host.url = self.url

    # -- HTTP helpers ------------------------------------------------------------------------------

    def _request(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json", "Authorization": "Bearer " + self.host.owner_token}
        request = urllib.request.Request(self.url + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def _get(self, path):
        return self._request("GET", path)

    def _post(self, path, body):
        return self._request("POST", path, body)

    def _make_project(self, name):
        folder = self.vault / "Projects" / name
        folder.mkdir(parents=True)
        (folder / (name + ".md")).write_text("# " + name, encoding="utf-8")
        return folder

    def _wait_for_main(self, timeout=5.0):
        """Poll state until Main leaves ``launching``. Returns (agent, state body)."""
        deadline = time.monotonic() + timeout
        agent = None
        while time.monotonic() < deadline:
            status, body = self._get("/api/owner/state")
            self.assertEqual(status, 200)
            main_id = body.get("main")
            if main_id:
                agent = next(a for a in body["agents"] if a["id"] == main_id)
                if agent["state"] != "launching":
                    return agent, body
            time.sleep(0.02)
        self.fail("Main never left launching: " + json.dumps(agent))


class MainStartTests(_HostCase):
    # -- projects ----------------------------------------------------------------------------------

    def test_projects_lists_canonical_projects_and_inbox_only(self):
        self._make_project("Portfolio")
        (self.vault / "Projects" / "NoCanonicalNote").mkdir(parents=True)
        (self.vault / "Projects" / ".hidden").mkdir(parents=True)
        status, body = self._get("/api/owner/projects")
        self.assertEqual(status, 200)
        names = {p["name"] for p in body["projects"]}
        self.assertIn("Portfolio", names)
        self.assertIn("Inbox", names)
        self.assertNotIn("NoCanonicalNote", names)
        self.assertNotIn(".hidden", names)
        portfolio = next(p for p in body["projects"] if p["name"] == "Portfolio")
        self.assertEqual(portfolio["folder"], "Projects/Portfolio")
        self.assertIsNone(portfolio["world"])

    def test_projects_reports_the_world_already_attached_to_a_folder(self):
        self._make_project("Portfolio")
        self.studio.add_world("portfolio", self.vault / "Projects" / "Portfolio", name="Portfolio")
        status, body = self._get("/api/owner/projects")
        self.assertEqual(status, 200)
        portfolio = next(p for p in body["projects"] if p["name"] == "Portfolio")
        self.assertEqual(portfolio["world"], "portfolio")

    # -- opening worlds ----------------------------------------------------------------------------

    def test_add_world_then_400_for_unlisted_folder_then_409_for_repeat(self):
        self._make_project("Portfolio")
        status, body = self._post("/api/owner/worlds", {"folder": "Projects/Portfolio"})
        self.assertEqual(status, 200)
        self.assertEqual(body["result"]["id"], "portfolio")
        self.assertEqual(body["result"]["folder"], str(self.vault / "Projects" / "Portfolio"))
        self.assertIn("state", body)
        self.assertIn("Robin opened Portfolio as a world", [a["text"] for a in body["state"]["activity"]])

        status2, body2 = self._post("/api/owner/worlds", {"folder": "Projects/Nope"})
        self.assertEqual(status2, 400)
        self.assertIn("error", body2)

        status3, _ = self._post("/api/owner/worlds", {"folder": "Projects/Portfolio"})
        self.assertEqual(status3, 409)

    def test_add_world_slug_is_made_unique(self):
        self._make_project("Portfolio")
        self._make_project("Portfolio Two")
        self.studio.add_world("portfolio", self.vault / "elsewhere", name="Elsewhere")
        status, body = self._post("/api/owner/worlds", {"folder": "Projects/Portfolio"})
        self.assertEqual(status, 200)
        self.assertNotEqual(body["result"]["id"], "portfolio")
        self.assertTrue(body["result"]["id"].startswith("portfolio-"))

    def test_desk_world_never_appears_in_state_worlds(self):
        self._make_project("Portfolio")
        self._post("/api/owner/worlds", {"folder": "Projects/Portfolio"})
        self._post("/api/owner/main", {"provider": "claude"})
        self._wait_for_main()
        status, body = self._get("/api/owner/state")
        self.assertEqual(status, 200)
        self.assertNotIn("desk", [w["id"] for w in body["worlds"]])
        self.assertIn("portfolio", [w["id"] for w in body["worlds"]])

    # -- starting Main -----------------------------------------------------------------------------

    def test_main_starts_launching_then_idle_with_provider_and_model_recorded(self):
        status, body = self._post("/api/owner/main", {"provider": "claude", "model": "sonnet"})
        self.assertEqual(status, 200)
        self.assertEqual(body["result"]["state"], "launching")
        self.assertEqual(body["state"]["main"], "agt_main")
        main_agent = next(a for a in body["state"]["agents"] if a["id"] == "agt_main")
        self.assertEqual(main_agent["state"], "launching")
        self.assertIn("Robin started Main (Claude sonnet)", [a["text"] for a in body["state"]["activity"]])

        agent, state_body = self._wait_for_main()
        self.assertEqual(agent["provider"], "claude")
        self.assertEqual(agent["model"], "sonnet")
        self.assertEqual(agent["role"], "main")
        self.assertEqual(state_body["desk"], self.studio.desk_thread())
        self.assertEqual(len(self.claude.specs), 1)

    def test_main_conflict_while_live_then_allowed_again_after_failure(self):
        status, _ = self._post("/api/owner/main", {"provider": "codex"})
        self.assertEqual(status, 200)
        self._wait_for_main()

        status2, body2 = self._post("/api/owner/main", {"provider": "codex"})
        self.assertEqual(status2, 409)
        self.assertIn("error", body2)

        self.studio.update("agt_main", failed="simulated crash")
        self.codex.fail = True
        status3, body3 = self._post("/api/owner/main", {"provider": "codex"})
        self.assertEqual(status3, 200)
        self.assertEqual(body3["result"]["state"], "launching")
        agent, state = self._wait_for_main()
        self.assertEqual(agent["state"], "failed")
        lines = [a["text"] for a in state["activity"] if a["agent"] == "agt_main"]
        self.assertTrue(lines and "Main failed to start: boom" in lines[-1], lines)
        self.codex.fail = False
        status5, _ = self._post("/api/owner/main", {"provider": "codex"})
        self.assertEqual(status5, 200)

    def test_desk_thread_created_once_across_relaunches(self):
        self._post("/api/owner/main", {"provider": "claude"})
        self._wait_for_main()
        desk_thread = self.studio.desk_thread()
        self.assertIsNotNone(desk_thread)

        self.studio.update("agt_main", failed="crash")
        self.claude.fail = True
        self._post("/api/owner/main", {"provider": "claude"})
        self._wait_for_main()

        self.assertEqual(self.studio.desk_thread(), desk_thread, "the desk thread is created only once")
        record = self.studio.book.thread(desk_thread)
        self.assertIn("agt_main", record["participants"])

    def test_model_validation(self):
        self._make_project("Portfolio")
        status, _ = self._post("/api/owner/main", {"provider": "claude", "model": "-rf"})
        self.assertEqual(status, 400)

        status2, _ = self._post("/api/owner/main", {"provider": "codex", "model": "not a valid model!"})
        self.assertEqual(status2, 400)

        status3, _ = self._post("/api/owner/main", {"provider": "codex", "model": "o3-mini"})
        self.assertEqual(status3, 200)
        self._wait_for_main()

    def test_the_page_is_offered_only_the_providers_the_host_has(self):
        status, body = self._get("/api/owner/providers")
        self.assertEqual(status, 200)
        self.assertEqual([p["id"] for p in body["providers"]], ["claude", "codex"])

    def test_a_new_claude_model_name_is_accepted(self):
        self._make_project("Portfolio")
        status, _ = self._post("/api/owner/main", {"provider": "claude", "model": "claude-opus-5-5"})
        self.assertEqual(status, 200)
        self._wait_for_main()

    def test_unknown_provider_is_rejected(self):
        status, body = self._post("/api/owner/main", {"provider": "gemini-cli"})
        self.assertEqual(status, 400)
        self.assertIn("error", body)


# -- closing ---------------------------------------------------------------------------------------

class CloseTests(_HostCase):
    """Close TAKAMA, optionally stopping every agent's native session."""

    def _start_main_and_a_pm(self):
        self._post("/api/owner/main", {"provider": "claude"})
        self._wait_for_main()
        self.studio.register("agt_pm", name="Portfolio PM", role="pm", world="desk", provider="codex",
                             session="sess-pm", parent="agt_main")

    def _states(self):
        _, body = self._get("/api/owner/state")
        return {a["id"]: a["state"] for a in body["agents"]}

    def test_close_and_stop_sessions_stops_every_session_then_quits(self):
        self._start_main_and_a_pm()
        status, body = self._post("/api/owner/close", {"stop_sessions": True})
        self.assertEqual(status, 200)
        self.assertEqual(sorted(body["result"]["stopped"]), ["Main", "Portfolio PM"])
        self.assertEqual(self.claude.stopped, ["sess-claude"])
        self.assertEqual(self.codex.stopped, ["sess-pm"])
        self.assertEqual(self._states(), {"agt_main": "resting", "agt_pm": "resting"})
        self.assertIsNone(self.studio.pump("agt_pm"))
        self.assertTrue(self.host.quit_event.wait(3))
        status2, _ = self._post("/api/owner/main", {"provider": "claude"})
        self.assertEqual(status2, 200)

    def test_close_leaving_sessions_running_stops_nothing(self):
        self._start_main_and_a_pm()
        status, body = self._post("/api/owner/close", {"stop_sessions": False})
        self.assertEqual(status, 200)
        self.assertEqual(body["result"]["stopped"], [])
        self.assertFalse(hasattr(self.claude, "stopped"))
        self.assertNotIn("stopped", self._states().values())
        self.assertTrue(self.host.quit_event.wait(3))

    def test_close_needs_an_explicit_choice(self):
        status, body = self._post("/api/owner/close", {})
        self.assertEqual(status, 400)
        self.assertIn("error", body)
        self.assertFalse(self.host.quit_event.wait(0.8))

    def test_one_failed_stop_is_reported_and_the_others_still_stop(self):
        self._start_main_and_a_pm()
        self.claude.stop_fail = True
        status, body = self._post("/api/owner/close", {"stop_sessions": True})
        self.assertEqual(status, 200)
        self.assertEqual(body["result"]["stopped"], ["Portfolio PM"])
        self.assertEqual(body["result"]["failed"][0]["name"], "Main")
        self.assertNotEqual(self._states()["agt_main"], "stopped")


if __name__ == "__main__":
    unittest.main()
