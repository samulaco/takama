"""Creative templates and the project page that leads with the work."""
import http.client
import json
import unittest

from server import owner_api
from test_viewer import HostCase


class Templates(HostCase):
    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=10)
        conn.request(method, path, body=json.dumps(body) if body is not None else None,
                     headers={"Authorization": "Bearer " + self.host.owner_token, "Content-Type": "application/json"})
        response = conn.getresponse()
        data = json.loads(response.read() or b"{}")
        conn.close()
        return response.status, data

    def test_the_templates_are_data(self):
        ids = [t["id"] for t in owner_api.templates()["templates"]]
        self.assertEqual(ids, ["film", "identity", "research", "deck", "app", "blank"])
        status, data = self.call("GET", "/api/owner/templates")
        self.assertEqual((status, len(data["templates"])), (200, 6))

    def test_a_film_project_records_its_studio_setup_and_asks_for_a_lead(self):
        status, data = self.call("POST", "/api/owner/worlds", {"name": "Night Ferry", "about": "A two-minute short.",
                                                             "template": "film", "lead": {"provider": "claude"}})
        self.assertEqual(status, 200, data)
        world = data["result"]
        note = (self.vault / "Projects/Night Ferry/Night Ferry.md").read_text()
        self.assertIn("takama-template: film", note)
        self.assertIn("## Studio", note)
        self.assertIn("Brief → References → Board → Takes → Crit → Pick → Cut", note)
        self.assertFalse((self.vault / "Projects/Night Ferry/WIP").exists(), "folders are made only when used")
        request = next(l for l in data["state"]["launches"] if l["id"] == world["lead_request"]["request"])
        self.assertEqual((request["proposer"], request["proposer_name"], request["role"], request["status"]),
                         ("robin", "Robin", "pm", "proposed"))
        self.assertEqual(request["grant"], ["Projects/Night Ferry"])
        self.assertIn("Board", request["task"])
        self.assertIn("open_room", request["task"])
        self.assertEqual(data["state"]["needs"][0]["kind"], "launch", "the lead waits on Robin's card")

    def test_unknown_templates_and_providers_are_refused_before_anything_is_made(self):
        status, _ = self.call("POST", "/api/owner/worlds", {"name": "X", "template": "opera"})
        self.assertEqual(status, 400)
        status, _ = self.call("POST", "/api/owner/worlds", {"name": "Y", "lead": {"provider": "gpt-9"}})
        self.assertEqual(status, 400)
        self.assertFalse((self.vault / "Projects/Y").exists())

    def test_the_project_page_leads_with_the_brief_references_and_takes(self):
        self.call("POST", "/api/owner/worlds", {"name": "Night Ferry", "about": "A two-minute short.", "template": "film"})
        wip = self.vault / "Projects/Night Ferry/WIP/Takes"
        wip.mkdir(parents=True)
        (wip / "take-1.mp4").write_bytes(b"x")
        status, data = self.call("GET", "/api/owner/project?world=night-ferry")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["brief"], "A two-minute short.")
        self.assertEqual(data["template"]["id"], "film")
        self.assertEqual([t["name"] for t in data["takes"]], ["take-1.mp4"])
        self.assertEqual(data["note"], "Projects/Night Ferry/Night Ferry.md")


if __name__ == "__main__":
    unittest.main()
