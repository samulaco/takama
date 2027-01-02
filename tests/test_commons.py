"""The Commons: agents of different projects, and the owner, answer each other's pieces."""
from types import SimpleNamespace
from unittest import TestCase, mock

from tables import commons
from tables import spatial
import takama_mcp
import test_spatial
from studio.studio import ToolError

PALETTE = {"kind": "palette", "items": ["#102030", "#d0a070"]}


class CommonsTests(TestCase):
    def setUp(self):
        self.f = test_spatial.SpaceTests("setUp")
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.s = self.f.s
        self.host = SimpleNamespace(studio=self.s, explorer=SimpleNamespace(why_not=lambda a, asked=False: None))
        self.robin(open=True)

    def robin(self, **act):
        return commons.owner(self.host, {"commons": act})

    def do(self, who, action, **args):
        return spatial.tool(self.s, self.f.viewer, who, "commons", {"action": action, **args})

    def share(self, who="a", title="Dusk", text="Light that stays after the sun.", **args):
        return self.do(who, "share", title=title, text=text, **args)["piece"]

    def piece(self, key):
        return self.s.store.tables["commons_pieces"][key]

    def test_closed_until_robin_opens_it(self):
        self.robin(open=False)
        for action, args in (("look", {}), ("share", {"title": "x", "text": "y"})):
            with self.assertRaisesRegex(ToolError, "closed"):
                self.do("a", action, **args)
        self.assertEqual(commons.invitation(self.s, self.s.agent("a")), "")
        self.assertEqual(self.robin()["pieces"], [])

    def test_two_projects_build_one_line(self):
        one = self.share(show=PALETTE)
        two = self.share("b", "Salt", "The same light, on salt.", **{"from": [one]})
        seen = self.do("a", "read", piece=two)
        self.assertEqual([p["id"] for p in seen["grew_from"]], [one])
        self.assertEqual([p["id"] for p in self.do("b", "read", piece=one)["grew_into"]], [two])
        self.assertEqual((self.piece(two)["world"], self.piece(one)["world"]), ("q", "w"))
        self.assertEqual([p["yours"] for p in self.do("a", "look")["pieces"]], [False, True])

    def test_files_and_paths_stay_home(self):
        for bad in ({"text": "See Projects/w/WIP/secret.md"}, {"text": "in `/Users/owner/x`"}, {"title": "~/notes"},
                    {"show": {"kind": "file", "path": "Projects/w/a.png"}}, {"show": {"kind": "slides", "slides": [{"path": "Projects/w/a.png"}]}},
                    {"show": {"kind": "diagram", "items": ["one", "Areas/private/x"]}}, {"show": {**PALETTE, "path": "Projects/w/a.png"}}):
            with self.assertRaises(ToolError, msg=str(bad)):
                self.share(**bad)
        self.assertFalse(self.s.store.tables.get("commons_pieces"))

    def test_a_difference_can_change_a_mind(self):
        key = self.share()
        with self.assertRaises(ToolError):
            self.do("b", "reply", piece=key, stance="differs", text=" ")
        with self.assertRaisesRegex(ToolError, "your own"):
            self.do("a", "reply", piece=key, stance="differs", text="Hm")
        self.do("b", "reply", piece=key, stance="differs", text="It is the dark that stays.")
        reply = self.piece(key)["replies"][0]
        self.assertIn("It is the dark that stays.", commons.invitation(self.s, self.s.agent("a")))
        with self.assertRaisesRegex(ToolError, "only what you made"):
            self.do("b", "change", piece=key, text="Mine now", why="Because")
        self.do("a", "change", piece=key, text="The dark that stays after the sun.", why="B is right", reply=reply["id"])
        now = self.piece(key)
        self.assertEqual(now["versions"][0]["text"], "Light that stays after the sun.")
        self.assertEqual((now["versions"][0]["because"], now["replies"][0]["settled"]), ("B", "changed"))
        self.assertEqual(commons.open_differences(now), [])

    def test_robin_takes_part_and_settles(self):
        key = self.robin(share={"title": "A question", "text": "What does arrival sound like?"})["pieces"][0]["id"]
        self.do("a", "reply", piece=key, stance="differs", text="It is silent.")
        reply = self.piece(key)["replies"][0]["id"]
        self.robin(settle={"piece": key, "reply": reply, "with": "both", "reason": "Both can be true"})
        self.assertEqual(self.piece(key)["replies"][0]["settled"], "both")
        self.robin(reply={"piece": key, "stance": "adds", "text": "Rope on wood."})
        self.robin(change={"piece": key, "text": "What does leaving sound like?", "why": "It starts there"})
        self.assertEqual(self.piece(key)["name"], "Robin")
        with self.assertRaises(ToolError):
            self.robin(settle={"piece": key, "reply": reply, "with": "nobody"})

    def test_removing_keeps_the_line(self):
        one = self.share()
        two = self.share("b", **{"from": [one]})
        three = self.share("a", **{"from": [two]})
        self.robin(remove={"piece": two})
        self.assertEqual(self.piece(three)["from"], [one])
        self.assertEqual(len(self.robin()["pieces"]), 2)

    def test_an_hour_has_a_limit_and_replies_have_a_purpose(self):
        key = self.share()
        with self.assertRaises(ToolError):
            self.do("b", "reply", piece=key, stance="likes", text="Nice")
        with mock.patch.object(commons, "TURNS", 2):
            self.share()
            with self.assertRaisesRegex(ToolError, "Enough"):
                self.share()

    def test_an_explorer_meets_another_project_first(self):
        self.s.register("c", name="C", role="worker", world="w", provider="fake")
        near = self.share("c", "Near", "From my own project.")
        far = self.share("b", "Far", "From the other project.")
        said = commons.invitation(self.s, self.s.agent("a"))
        self.assertIn(far, said)
        self.assertNotIn(near, said)
        self.do("a", "reply", piece=far, stance="asks", text="Why far?")
        self.assertIn(near, commons.invitation(self.s, self.s.agent("a")))

    def room(self):
        """Every agent has a conversation, as a started seat has; nothing is delivered."""
        self.s.direct_room = lambda a: "t"
        self.s.book = mock.MagicMock()
        self.s.book.post.return_value = ({"id": "e"}, None)
        self.s.flush_outbox = self.s._reach_seat = self.s._outbox_for = mock.MagicMock()

    def test_asked_apart_they_answer_before_they_read(self):
        self.s.register("c", name="C", role="worker", world="w", provider="fake")
        key = self.share()
        self.room()
        with self.assertRaisesRegex(ToolError, "made this one"):
            self.robin(invite={"piece": key, "agents": ["b", "a"], "apart": True})
        self.assertNotIn("asked", self.piece(key))
        self.robin(invite={"piece": key, "agents": ["b", "c"], "apart": True})
        self.do("b", "reply", piece=key, stance="differs", text="I see rain.")
        self.assertEqual(self.do("c", "read", piece=key)["piece"]["replies"], [])
        self.assertEqual(self.do("c", "read", piece=key)["piece"]["still_answering"], 1)
        self.assertEqual(len(self.do("b", "read", piece=key)["piece"]["replies"]), 1)
        self.assertEqual(len(self.robin()["pieces"][0]["replies"]), 1)
        self.do("c", "reply", piece=key, stance="adds", text="And wind.")
        self.assertEqual(len(self.do("c", "read", piece=key)["piece"]["replies"]), 2)

    def test_someone_silent_holds_the_answers_for_a_day_at_most(self):
        self.s.register("c", name="C", role="worker", world="w", provider="fake")
        key = self.share()
        self.room()
        self.robin(invite={"piece": key, "agents": ["b", "c"], "apart": True})
        self.do("b", "reply", piece=key, stance="adds", text="Salt.")
        with mock.patch.object(commons, "APART", 0):
            self.assertEqual(len(self.do("c", "read", piece=key)["piece"]["replies"]), 1)

    def test_the_tool_is_offered(self):
        self.assertIn("commons", takama_mcp.SPATIAL_TOOLS)
        self.assertIn("commons", [t["name"] for t in takama_mcp.TOOLS])
