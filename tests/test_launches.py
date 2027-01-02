"""Launch requests (propose -> frozen revision -> idempotent approval)."""
import json
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from agents import delivery
import host as host_mod
from studio import launches
from studio import studio as studio_mod
from core import threads
from core.coordination_store import CoordinationStore
from host_case import AnyHost, RecordingProvider, fake_mailroom
from core.turns import TurnReceipts
from sandbox_case import codex_writable


class LaunchTests(AnyHost):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.vault = root / "vault"
        (self.vault / "Projects" / "Portfolio" / "Drafts").mkdir(parents=True)
        (self.vault / "Projects" / "Other").mkdir(parents=True)
        self.use_work_root(root / "work")
        self.store = CoordinationStore(root / "state")
        self.mail = fake_mailroom()
        self.codex = RecordingProvider("sess-pm")
        deliverer = delivery.Deliverer({"codex": self.codex}, None, TurnReceipts(self.store))
        self.studio = studio_mod.Studio(self.store, threads.ThreadBook(self.store), self.mail, deliverer,
                                        vault=self.vault)
        self.studio.add_world("portfolio", self.vault / "Projects" / "Portfolio", name="Portfolio")
        self.studio.add_world("desk", root / "desk", name="Desk")
        desk = self.studio.book.open("desk", root / "desk", "Main", ["agt_main", studio_mod.ROBIN])
        self.studio.set_desk(desk["id"])
        self.studio.register("agt_main", name="Main", role="main", world="desk", provider="codex", session="m")
        self.tokens = host_mod.Tokens(self.store)
        self.host = host_mod.Host(self.studio, self.tokens, adapters={"codex": self.codex}, vault=self.vault,
                                  state_root=root / "state-root")
        self.host.charter.no_card = set()
        self.serve()
        self.host.url = self.url

    def post(self, path, body):
        request = urllib.request.Request(self.host.url + path, data=json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json",
                                                  "Authorization": "Bearer " + self.host.owner_token})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def propose_pm(self, **over):
        args = {"role": "pm", "name": "Portfolio PM", "world": "portfolio", "provider": "codex",
                "grant": ["Projects/Portfolio/Drafts"], "task": "Draft the hero section."}
        args.update(over)
        return self.host.call_tool("agt_main", "propose_agent", args)

    def wait_launched(self, request_id):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            status = self.host.launches.get(request_id)["status"]
            if status in ("launched", "failed"):
                return status
            time.sleep(0.02)
        return self.host.launches.get(request_id)["status"]

    def test_proposal_appears_as_something_robin_must_decide_and_nothing_starts(self):
        result = self.propose_pm()
        state = self.host.robin_state()
        self.assertEqual(state["needs"][0]["kind"], "launch")
        self.assertEqual(state["launches"][0]["grant"], ["Projects/Portfolio/Drafts", "Projects/Portfolio/TAKAMA"])
        self.assertEqual(self.codex.specs, [])
        self.assertEqual(result["status"], "proposed")

    def test_one_approval_launches_exactly_one_agent_even_when_repeated(self):
        request = self.propose_pm()["request"]
        status1, first = self.post("/api/owner/launch_approve", {"request": request, "revision": 1})
        status2, second = self.post("/api/owner/launch_approve", {"request": request, "revision": 1})
        self.assertEqual((status1, status2), (200, 200))
        self.assertEqual(first["result"]["agent"], second["result"]["agent"])
        self.assertEqual(self.wait_launched(request), "launched")
        self.assertEqual(len(self.codex.specs), 1)
        agent = self.studio.agent(launches.agent_id_for(request))
        self.assertEqual(agent["parent"], "agt_main")
        self.assertEqual(agent["grant"], ["Projects/Portfolio/Drafts", "Projects/Portfolio/TAKAMA"])
        self.assertIn("TAKAMA/handoff.md", self.codex.specs[0].prompt)

    def test_an_edit_makes_a_new_revision_and_a_stale_approval_is_refused(self):
        request = self.propose_pm()["request"]
        status, body = self.post("/api/owner/launch_change", {"request": request, "revision": 1,
                                                             "changes": {"grant": ["Projects/Portfolio/Drafts/hero"],
                                                                         "task": "Only the hero, please."}})
        self.assertEqual(status, 200, body)
        self.assertEqual(body["result"]["revision"], 2)
        status, _ = self.post("/api/owner/launch_approve", {"request": request, "revision": 1})
        self.assertEqual(status, 409)
        self.assertEqual(self.codex.specs, [])
        status, _ = self.post("/api/owner/launch_approve", {"request": request, "revision": 2})
        self.assertEqual(status, 200)
        self.wait_launched(request)
        self.assertEqual(self.studio.agent(launches.agent_id_for(request))["grant"],
                         ["Projects/Portfolio/Drafts/hero", "Projects/Portfolio/TAKAMA"])

    def test_defaults_pm_writes_its_project_and_a_worker_its_exploration_folder(self):
        request = self.propose_pm(grant=[])["request"]
        self.assertEqual(self.host.launches.get(request)["request"]["grant"], ["Projects/Portfolio"])
        self.post("/api/owner/launch_approve", {"request": request, "revision": 1})
        self.assertEqual(self.wait_launched(request), "launched")
        pm = launches.agent_id_for(request)
        worker = self.host.call_tool(pm, "propose_agent", {"role": "worker", "name": "Hero Sketch",
                                                           "provider": "codex", "task": "t"})
        self.assertEqual(self.host.launches.get(worker["request"])["request"]["grant"],
                         ["Projects/Portfolio/Exploration/Hero-Sketch"])

    def test_an_approved_folder_that_does_not_exist_yet_is_created_and_writable(self):
        request = self.propose_pm()["request"]
        self.post("/api/owner/launch_approve", {"request": request, "revision": 1})
        self.assertEqual(self.wait_launched(request), "launched")
        self.assertTrue((self.vault / "Projects" / "Portfolio" / "TAKAMA").is_dir())
        roots = codex_writable(self.codex.specs[0].flags)
        self.assertIn(str((self.vault / "Projects" / "Portfolio" / "TAKAMA").resolve()), roots)

    def test_the_chat_entry_names_its_launch_request(self):
        request = self.propose_pm()["request"]
        entries = self.studio.book.entries(self.studio.desk_thread())
        self.assertEqual([e.get("request") for e in entries if e["kind"] == "launch"], [request])

    def test_main_sees_the_open_project_worlds_in_peers(self):
        result = self.host.call_tool("agt_main", "peers", {})
        self.assertIn("portfolio", [w["world"] for w in result["worlds"]])
        self.assertNotIn("desk", [w["world"] for w in result["worlds"]])

    def test_a_folder_inside_a_granted_folder_is_not_listed_twice(self):
        request = self.propose_pm(grant=["Projects/Portfolio"])["request"]
        self.assertEqual(self.host.launches.get(request)["request"]["grant"], ["Projects/Portfolio"])

    def test_a_model_name_cannot_be_a_cli_flag(self):
        for bad in ("--full-auto", "-m", "a b", "x;y"):
            with self.assertRaises(studio_mod.ToolError):
                self.propose_pm(model=bad)
        self.assertEqual(self.propose_pm(model="gpt-5.1-codex")["status"], "proposed")

    def test_declined_requests_never_launch(self):
        request = self.propose_pm()["request"]
        self.assertEqual(self.post("/api/owner/launch_decline", {"request": request, "revision": 1})[0], 200)
        self.assertEqual(self.post("/api/owner/launch_approve", {"request": request, "revision": 1})[0], 409)
        self.assertEqual(self.codex.specs, [])

    def test_hierarchy_and_grant_subsets_are_enforced(self):
        with self.assertRaises(studio_mod.ToolError):
            self.propose_pm(grant=["Projects/Other"])
        with self.assertRaises(studio_mod.ToolError):
            self.propose_pm(grant=["../outside"])
        with self.assertRaises(studio_mod.ToolError):
            self.propose_pm(role="worker")
        request = self.propose_pm()["request"]
        self.post("/api/owner/launch_approve", {"request": request, "revision": 1})
        self.wait_launched(request)
        pm = launches.agent_id_for(request)
        with self.assertRaises(studio_mod.ToolError):
            self.host.call_tool(pm, "propose_agent", {"role": "worker", "name": "w", "provider": "codex",
                                                      "grant": ["Projects/Portfolio"], "task": "t"})
        ok = self.host.call_tool(pm, "propose_agent", {"role": "worker", "name": "w", "provider": "codex",
                                                       "grant": ["Projects/Portfolio/Drafts/hero"], "task": "t"})
        self.assertEqual(ok["status"], "proposed")
        self.assertEqual(self.host.launches.get(ok["request"])["request"]["world"], "portfolio")

    def test_a_failed_launch_is_reported_and_an_interrupted_one_recovers_as_failed(self):
        self.codex.fail = True
        request = self.propose_pm()["request"]
        self.post("/api/owner/launch_approve", {"request": request, "revision": 1})
        self.assertEqual(self.wait_launched(request), "failed")
        self.assertIn("boom", self.host.launches.get(request)["error"])
        other = self.propose_pm(name="Second PM")["request"]
        self.host.launches.begin_approval(other, 1)
        self.assertEqual(self.host.launches.recover(), [other])
        self.assertEqual(self.host.launches.get(other)["status"], "failed")


if __name__ == "__main__":
    unittest.main()
