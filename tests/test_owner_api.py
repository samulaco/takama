"""The owner's endpoints (``OWNER_API.md``) over real HTTP: host.py and owner_api.py together.

Providers, the transport and the Terminal opener are fakes.
"""
import http.client
import os
import json
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from agents import delivery
from studio import studio as studio_mod
from core import threads
import host as host_mod
from server import host_http
from core.coordination_store import CoordinationStore
from core.turns import TurnReceipts
from host_case import AnyHost, fake_mailroom

MAIN, PM, WORKER, OTHER = "agt_main", "agt_pm01", "agt_worker", "agt_other"


class FakeAdapter:
    """Stands in for a provider adapter: the terminal commands are exercised here."""

    def attach_command(self, session):
        return ["/usr/bin/true", "--session", session]

    def interactive_argv(self, session, *, cwd, flags=()):
        return ["/usr/bin/true", "--session", session] + list(flags)


class FakeAttach:
    """Implements both the delivery-time check and the one-scan snapshot used by the host."""

    def __init__(self):
        self.who = set()

    def attached(self, provider, session):
        return (provider, session) in self.who

    def attached_set(self):
        return set(self.who)


class RobinApiTests(AnyHost):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = Path(self.tmp.name)
        self.store = CoordinationStore(self.vault / "state")
        self.attach = FakeAttach()
        self.mail = fake_mailroom()
        deliverer = delivery.Deliverer({"fake": FakeAdapter()}, self.attach, TurnReceipts(self.store))
        self.studio = studio_mod.Studio(self.store, threads.ThreadBook(self.store), self.mail, deliverer,
                                        vault=self.vault)
        self.studio.add_world("w", self.vault / "Projects" / "W")
        desk = self.studio.book.open("desk", self.vault / "Operations", "Desk", [MAIN, studio_mod.ROBIN])
        self.studio.set_desk(desk["id"])
        self.studio.register(MAIN, name="Main", role="main", world="desk", provider="fake", session="sess-main")
        self.studio.register(PM, name="PM", role="pm", world="w", provider="fake", session="sess-pm", parent=MAIN)
        self.studio.register(WORKER, name="designer", role="worker", world="w", provider="fake",
                             session="sess-worker", parent=PM)
        self.studio.register(OTHER, name="other", role="worker", world="w", provider="fake", session=None)
        self.studio.update(WORKER, grant=["Projects/W/Deliverables"])
        self.calls = []
        self.tokens = host_mod.Tokens(self.store)
        self.host = host_mod.Host(self.studio, self.tokens, open_terminal=self._fake_opener, vault=self.vault)
        self.serve()

    def _fake_opener(self, argv):
        self.calls.append(argv)
        return "opened " + " ".join(argv)

    # -- HTTP helpers ------------------------------------------------------------------------------

    def _request(self, method, path, body=None, token=None):
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        request = urllib.request.Request(self.url + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    def _get_json(self, path, token=None):
        status, headers, raw = self._request("GET", path, token=token)
        return status, headers, (json.loads(raw) if raw else {})

    def _post_json(self, path, body, token=None):
        status, headers, raw = self._request("POST", path, body=body, token=token)
        return status, headers, (json.loads(raw) if raw else {})

    def robin(self, path, body):
        return self._post_json(path, body, token=self.host.owner_token)

    # -- host header and key -----------------------------------------------------------------------

    def test_foreign_host_header_is_refused(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1])
        try:
            conn.putrequest("GET", "/api/health", skip_host=True)
            conn.putheader("Host", "evil.example:9999")
            conn.endheaders()
            response = conn.getresponse()
            self.assertEqual(response.status, 403)
        finally:
            conn.close()

    def test_owner_endpoints_require_the_owner_token(self):
        status, _, _ = self._get_json("/api/owner/state")
        self.assertEqual(status, 401)
        status2, _, _ = self._post_json("/api/owner/release", {"agent": OTHER})
        self.assertEqual(status2, 401)

    # -- static files ------------------------------------------------------------------------------

    def test_root_serves_the_page_with_security_headers(self):
        status, headers, body = self._request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("Content-Security-Policy", headers)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertIn(b"<html", body.lower())
        self.assertEqual(body, (host_http.UI_DIR / "space.html").read_bytes())

    def test_static_traversal_and_dotfiles_are_refused(self):
        for path in ("/../host.py", "/..%2fhost.py", "/%2e%2e/host.py", "/.env", "/host.py"):
            status, _, _ = self._request("GET", path)
            self.assertEqual(status, 404, path)

    # -- state -------------------------------------------------------------------------------------

    def test_state_shape_and_needs_ordering(self):
        decision = self.studio.request_decision(WORKER, "Ship it?", ["Yes", "No"])
        self.studio.report(PM, "Palette done.")
        self.studio.report(MAIN, "Nothing else to report.")
        self.studio.update(OTHER, held_uncertain=True)
        status, _, body = self._get_json("/api/owner/state", token=self.host.owner_token)
        self.assertEqual(status, 200)
        self.assertEqual(body["version"], 3)
        self.assertEqual(body["desk"], self.studio.desk_thread())
        self.assertEqual(body["main"], MAIN)
        self.assertEqual({w["id"] for w in body["worlds"]}, {"w"})
        self.assertEqual([n["kind"] for n in body["needs"]], ["decision", "held"])
        self.assertEqual({r["agent"] for r in body["reports"]}, {PM, MAIN}, "reports to Main and to Robin")
        self.assertEqual(body["needs"][0]["entry"], decision["id"])
        held_agent = next(a for a in body["agents"] if a["id"] == OTHER)
        self.assertEqual(held_agent["state"], "held")

    # -- decisions and reports ---------------------------------------------------------------------

    def test_decide_once_then_conflict(self):
        entry = self.studio.request_decision(WORKER, "Ship it?", ["Yes", "No"])
        status, _, body = self.robin("/api/owner/decide", {"entry": entry["id"], "option": "Yes"})
        self.assertEqual(status, 200)
        self.assertEqual(body["result"]["kind"], "answer")
        self.assertEqual(body["result"]["text"], "Yes")
        self.assertIn("agents", body["state"])
        status2, _, _ = self.robin("/api/owner/decide", {"entry": entry["id"], "option": "No"})
        self.assertEqual(status2, 409)

    def test_decide_by_index(self):
        entry = self.studio.request_decision(WORKER, "Ship it?", ["Yes", "No"])
        status, _, body = self.robin("/api/owner/decide", {"entry": entry["id"], "option": 1})
        self.assertEqual(status, 200)
        self.assertEqual(body["result"]["text"], "No")

    def test_reading_a_report_marks_it_then_changes(self):
        report_a = self.studio.report(WORKER, "Deliverable ready.")
        status, _, body = self.robin("/api/owner/report_read", {"entry": report_a["id"]})
        self.assertEqual(status, 200)
        self.assertEqual(body["result"], {"entry": report_a["id"], "status": "read"})
        self.assertEqual(self.studio.book.replies_to(report_a["id"]), [])
        status2, _, _ = self.robin("/api/owner/report_read", {"entry": report_a["id"]})
        self.assertEqual(status2, 200)

        report_b = self.studio.report(WORKER, "Second deliverable.")
        status3, _, body3 = self.robin("/api/owner/changes", {"entry": report_b["id"], "text": "Revise the intro."})
        self.assertEqual(status3, 200)
        self.assertEqual(body3["result"]["kind"], "changes")
        status4, _, _ = self.robin("/api/owner/changes", {"entry": report_b["id"], "text": "again"})
        self.assertEqual(status4, 409)

    # -- the owner writing -------------------------------------------------------------------------

    def test_robin_post_joins_thread_and_rings_the_other_participant(self):
        entry = self.studio.report(WORKER, "Status update.")
        thread = entry["thread"]
        status, _, _ = self.robin("/api/owner/post", {"thread": thread, "text": "Thanks, keep going."})
        self.assertEqual(status, 200)
        record = self.studio.book.thread(thread)
        self.assertIn(studio_mod.ROBIN, record["participants"])
        pending = self.mail.take(WORKER, maximum=10, timeout=0.2)
        self.assertTrue(any(d.envelope["thread"] == thread for d in pending))
        self.mail.ack(pending)

    def test_robin_on_mains_thread_speaks_to_main_only(self):
        self.studio.request_decision(PM, "Which teal?", ["calm", "bright"])
        status, _, _ = self.robin("/api/owner/post", {"thread": self.studio.desk_thread(), "text": "Hi Main."})
        self.assertEqual(status, 200)
        entries = self.studio.book.entries(self.studio.desk_thread())
        self.assertEqual(entries[-1]["to"], [MAIN])
        self.assertEqual(self.mail.take(PM, maximum=10, timeout=0.2), [])

    def test_main_on_its_thread_speaks_to_robin_only(self):
        self.studio.request_decision(PM, "Which teal?", ["calm", "bright"])
        entry = self.studio.post(MAIN, self.studio.desk_thread(), "Morning, Robin.")
        self.assertEqual(entry["to"], [studio_mod.ROBIN])
        self.assertEqual(self.mail.take(PM, maximum=10, timeout=0.2), [])

    # -- Main's report and receipts ----------------------------------------------------------------

    def test_mains_report_lands_on_the_desk(self):
        entry = self.studio.report(MAIN, "Everything is steady.")
        self.assertEqual(entry["thread"], self.studio.desk_thread())
        self.assertEqual(entry["to"], [studio_mod.ROBIN])
        self.assertEqual(entry["kind"], "report")

    def test_report_tool_threads_files_through_the_host(self):
        grant_dir = self.vault / "Projects" / "W" / "Deliverables"
        grant_dir.mkdir(parents=True, exist_ok=True)
        (grant_dir / "final.md").write_text("done", encoding="utf-8")
        token = self.tokens.issue(WORKER)
        status, _, raw = self._request("POST", "/api/tool/report",
                                       body={"text": "Filed.", "files": ["Projects/W/Deliverables/final.md"]},
                                       token=token)
        body = json.loads(raw)
        self.assertEqual(status, 200)
        receipt = body["result"]["receipts"][0]
        self.assertEqual(receipt, {"path": "Projects/W/Deliverables/final.md", "exists": True, "bytes": 4,
                                   "modified": receipt["modified"]})

        status2, _, raw2 = self._request("POST", "/api/tool/report",
                                         body={"text": "Outside.", "files": ["Areas/Career.md"]}, token=token)
        body2 = json.loads(raw2)
        self.assertEqual(status2, 200)
        self.assertIn("outside the agent's grant", body2["error"])

    # -- activity ----------------------------------------------------------------------------------

    def test_activity_never_carries_message_text_and_is_capped(self):
        secret = "the launch codes are 42"
        self.studio.report(WORKER, secret)
        texts = " ".join(r["text"] for r in self.store.tables.get("activity", {}).values())
        self.assertNotIn(secret, texts)
        for i in range(520):
            self.studio.note("filler " + str(i))
        self.assertLessEqual(len(self.store.tables.get("activity", {})), 500)
        status, _, body = self._get_json("/api/owner/state", token=self.host.owner_token)
        self.assertEqual(status, 200)
        self.assertLessEqual(len(body["activity"]), 40)

    # -- threads -----------------------------------------------------------------------------------

    def test_thread_view_with_since_and_status(self):
        entry = self.studio.request_decision(WORKER, "Ship it?", ["Yes", "No"])
        thread = entry["thread"]
        self.studio.robin_decide(entry["id"], "Yes")
        status, _, body = self._get_json("/api/owner/thread/" + thread, token=self.host.owner_token)
        self.assertEqual(status, 200)
        self.assertEqual(len(body["entries"]), 2)
        self.assertEqual(body["entries"][0]["status"], "answered")
        self.assertEqual(body["entries"][0]["options"], ["Yes", "No"])
        self.assertEqual(body["entries"][1]["from_name"], "Robin")

        status2, _, body2 = self._get_json("/api/owner/thread/" + thread + "?since=" + entry["id"],
                                           token=self.host.owner_token)
        self.assertEqual(status2, 200)
        self.assertEqual(len(body2["entries"]), 1)
        self.assertEqual(body2["entries"][0]["kind"], "answer")

    def test_threads_list_for_a_world(self):
        self.studio.report(WORKER, "Ping.")
        status, _, body = self._get_json("/api/owner/threads?world=w", token=self.host.owner_token)
        self.assertEqual(status, 200)
        self.assertTrue(body["threads"])
        self.assertTrue(all(t["world"] == "w" for t in body["threads"]))

    # -- new projects, open items ------------------------------------------------------------------

    def test_robin_starts_a_new_project_from_the_template(self):
        (self.vault / "Templates").mkdir()
        (self.vault / "Templates" / "Project.md").write_text(
            "---\ntype: project\ncreated: {{date}}\nsummary:\n---\n\n# {{title}}\n\n## What It Is\n\n*One paragraph.*\n\n"
            "## History\n\n| Date | Update |\n|------|--------|\n| YYYY-MM-DD | Project created |\n")
        status, _, body = self.robin("/api/owner/worlds", {"name": "Night Ferry", "about": "A short film about a ferry."})
        self.assertEqual(status, 200, body)
        note = self.vault / "Projects" / "Night Ferry" / "Night Ferry.md"
        text = note.read_text()
        self.assertIn("# Night Ferry", text)
        self.assertIn("summary: A short film about a ferry.", text)
        self.assertIn("## What It Is\n\nA short film about a ferry.\n", text)
        self.assertIn("Project created in TAKAMA", text)
        self.assertNotIn("{{", text)
        self.assertEqual(body["result"]["name"], "Night Ferry")
        self.assertIn(body["result"]["id"], self.studio.store.tables["worlds"])

    def test_a_new_project_never_overwrites_or_escapes(self):
        (self.vault / "Projects" / "Kibun").mkdir(parents=True)
        status, _, _ = self.robin("/api/owner/worlds", {"name": "kibun"})
        self.assertEqual(status, 409)
        for bad in ("", "../Escape", "a/b", ".hidden", "Inbox", "x" * 61, "Ends with a dot."):
            status, _, _ = self.robin("/api/owner/worlds", {"name": bad})
            self.assertEqual(status, 400, bad)
        self.assertFalse((self.vault / "Escape").exists())

    def test_a_new_project_works_without_a_template(self):
        status, _, body = self.robin("/api/owner/worlds", {"name": "Plain"})
        self.assertEqual(status, 200, body)
        self.assertIn("# Plain", (self.vault / "Projects" / "Plain" / "Plain.md").read_text())

    def test_open_items_show_who_they_are_for(self):
        entry = self.studio.report(WORKER, "Draft is ready.")
        _, _, body = self._get_json("/api/owner/threads?world=w", token=self.host.owner_token)
        items = [i for t in body["threads"] for i in t["open"]]
        self.assertEqual([(i["entry"], i["for_robin"], i["to_names"]) for i in items], [(entry["id"], False, ["PM"])])
        _, _, state = self._get_json("/api/owner/state", token=self.host.owner_token)
        self.assertNotIn(entry["id"], [n["entry"] for n in state["needs"]])

    def test_a_report_to_robin_in_a_project_thread_reaches_his_reports_menu(self):
        first = self.studio.report(WORKER, "Draft is ready.")
        entry = self.studio.post(PM, first["thread"], "Robin, this needs your call.", to=[studio_mod.ROBIN], kind="report")
        _, _, state = self._get_json("/api/owner/state", token=self.host.owner_token)
        self.assertNotIn(entry["id"], [n["entry"] for n in state["needs"]])
        report = next(r for r in state["reports"] if r["entry"] == entry["id"])
        self.assertEqual((report["status"], report["agent"], report["title"]), ("unread", PM, "Robin, this needs your call."))
        self.studio.robin_read_report(entry["id"])
        _, _, state = self._get_json("/api/owner/state", token=self.host.owner_token)
        self.assertEqual(next(r for r in state["reports"] if r["entry"] == entry["id"])["status"], "read")

    def test_a_stopped_agent_is_not_reachable(self):
        self.studio.update(PM, stopped=True)
        peers = {p["id"]: p for p in self.studio.peers(MAIN)}
        self.assertEqual((peers[PM]["reachable"], peers[PM]["state"]), (False, "stopped"))
        self.assertEqual((peers[WORKER]["reachable"], peers[WORKER]["state"]), (True, "available"))

    # -- terminal and release ----------------------------------------------------------------------

    def test_terminal_opens_with_a_fake_opener_and_conflicts_without_a_session(self):
        status, _, body = self.robin("/api/owner/terminal", {"agent": WORKER})
        self.assertEqual(status, 200)
        self.assertTrue(body["result"]["opened"])
        self.assertEqual(len(self.calls), 1)

        status2, _, _ = self.robin("/api/owner/terminal", {"agent": OTHER})
        self.assertEqual(status2, 409)

    def test_the_outside_terminal_keeps_the_agents_limits_and_refuses_an_outdated_agent(self):
        self.studio.update(WORKER, flags=["-c", "default_permissions=takama"])
        status, _, _ = self.robin("/api/owner/terminal", {"agent": WORKER})
        self.assertEqual(status, 200)
        self.assertIn("default_permissions=takama", self.calls[-1])
        self.studio.update(WORKER, policy=None)
        status, _, body = self.robin("/api/owner/terminal", {"agent": WORKER})
        self.assertEqual(status, 409)
        self.assertIn("security update", json.dumps(body))

    def test_release_clears_held(self):
        self.studio.update(OTHER, held_uncertain=True)
        status, _, _ = self.robin("/api/owner/release", {"agent": OTHER})
        self.assertEqual(status, 200)
        self.assertFalse(self.studio.agent(OTHER)["held_uncertain"])


if __name__ == "__main__":
    unittest.main()


# -- the owner's key -------------------------------------------------------------------------------

class OwnerTokenFile(unittest.TestCase):
    """An older robin-token key file is renamed to owner-token."""

    def test_an_old_robin_token_carries_over(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "robin-token").write_text("robin_kept\n")
            os.chmod(root / "robin-token", 0o600)
            self.assertEqual(host_mod.load_owner_token(root), "robin_kept")
            self.assertFalse((root / "robin-token").exists())
            self.assertEqual((root / "owner-token").stat().st_mode & 0o777, 0o600)

    def test_a_new_key_is_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            token = host_mod.load_owner_token(root)
            self.assertTrue(token.startswith("owner_"))
            self.assertEqual((root / "owner-token").stat().st_mode & 0o777, 0o600)
            self.assertEqual(host_mod.load_owner_token(root), token)
