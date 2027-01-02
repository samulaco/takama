"""Koma's video tools, wired to the owner's page: the owner route, the seat view, and who may."""
import http.client
import json
import unittest

from server import owner_api
from work import koma_kit
from host_case import HostCase


class KomaWiring(HostCase):
    def setUp(self):
        super().setUp()
        self.studio.register("agt_w", name="W", role="worker", world="portfolio", provider="codex", session="w")
        self.studio.update("agt_w", grant=["Projects/Portfolio/Exploration/W"])
        self.studio.register("agt_h", name="H", role="worker", world="portfolio", provider="hermes", session="h")
        self.serve()

    def call(self, name, body, token):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=10)
        conn.request("POST", "/api/owner/" + name, body=json.dumps(body),
                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
        response = conn.getresponse()
        data = json.loads(response.read() or b"{}")
        conn.close()
        return response.status, data

    def view(self, agent_id):
        return next(a for a in owner_api.state(self.studio)["agents"] if a["id"] == agent_id)

    def test_a_seat_token_is_refused_seat_koma_and_nothing_changes(self):
        seat = self.host.tokens.issue("agt_w")
        for token in (seat, self.host.tokens.issue("agt_main"), "tak_forged"):
            self.assertEqual(self.call("seat_koma", {"agent": "agt_w", "on": True}, token)[0], 401)
        self.assertFalse(koma_state(self.studio, "agt_w"))

    def test_the_owner_toggles_it_and_the_seat_view_shows_it(self):
        status, data = self.call("seat_koma", {"agent": "agt_w", "on": True}, self.host.owner_token)
        self.assertEqual(status, 200)
        self.assertEqual(data["result"]["koma"], True)
        self.assertIs(koma_state(self.studio, "agt_w"), True)
        self.assertIs(self.view("agt_w")["koma"], True)
        self.assertEqual(self.call("seat_koma", {"agent": "agt_w", "on": False}, self.host.owner_token)[0], 200)
        self.assertIs(self.view("agt_w")["koma"], False)

    def test_only_a_worker_on_a_brand_that_can_carry_it(self):
        self.assertNotEqual(self.call("seat_koma", {"agent": "agt_h", "on": True}, self.host.owner_token)[0], 200)
        self.assertNotEqual(self.call("seat_koma", {"agent": "agt_main", "on": True}, self.host.owner_token)[0], 200)
        self.assertNotEqual(self.call("seat_koma", {"agent": "agt_w", "on": "yes"}, self.host.owner_token)[0], 200)
        self.assertNotIn("koma", self.view("agt_main"))


def koma_state(studio, agent_id):
    return koma_kit.state(studio, agent_id)


if __name__ == "__main__":
    unittest.main()
