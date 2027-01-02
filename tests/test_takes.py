"""Takes: what a report hands in, how each is numbered, which one was picked, and what it cost."""
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agents import grants
from core import kits
from core import write_scope
from agents import read_scope
from studio import studio as studio_mod
from studio import launch
from work import takes as takes_mod
from server import owner_api
from agents import packets
from agents import delivery
import host as host_mod
from core import threads
from core.coordination_store import CoordinationStore
from core.turns import TurnReceipts
from core import costs
from host_case import HostCase
from test_seats import fake_stores
from test_provider_registry import gemini_switched_on
from test_launch import RecordingAdapter


class Crew(HostCase):
    """A PM, two makers on Codex and Gemini and a Claude critic in the Portfolio world (no tests of its own)."""

    def crew(self):
        self.studio.register("agt_pmlead1", name="Portfolio PM", role="pm", world="portfolio", provider="codex",
                             session="p", parent="agt_main")
        for agent_id, name, provider, session in (("agt_maker01", "Maker One", "codex", "thr-1"),
                                                  ("agt_maker02", "Maker Two", "gemini", "conv-1"),
                                                  ("agt_critic1", "Crit", "claude", "s-crit")):
            self.studio.register(agent_id, name=name, role="worker", world="portfolio", provider=provider,
                                 session=session, parent="agt_pmlead1")
        for agent_id, folder in (("agt_maker01", "maker-one"), ("agt_maker02", "maker-two")):
            rel = "Projects/Portfolio/Exploration/" + folder
            (self.vault / rel).mkdir(parents=True, exist_ok=True)
            self.studio.update(agent_id, grant=[rel])
        self.studio.kit_roots = fake_stores(Path(os.path.realpath(self.tmp.name)))

    def files(self, *names, folder="Projects/Portfolio/Exploration/maker-one"):
        for name in names:
            (self.vault / folder / name).write_text("x")
        return [folder + "/" + n for n in names]


# -- a closed folder -------------------------------------------------------------------------------

class ClosedFolder(Crew):
    def test_no_project_seat_may_read_takes_an_older_version_held_back(self):
        sight = read_scope.for_agent(self.vault, "worker", self.vault / "Projects/Portfolio")
        self.assertIn(os.path.realpath(self.vault / "Projects/Portfolio") + "/TAKAMA/held", [str(p) for p in sight.private])
        self.assertGreaterEqual(grants.POLICY, 6, "seats started under an older policy are rebuilt with it")

    def test_no_agent_writes_there(self):
        scope = write_scope.for_grant(self.vault, ["Projects/Portfolio"])
        allowed, why = scope.check(str(self.vault / "Projects/Portfolio/TAKAMA/held/r/round-1/agt_maker01/planted.png"))
        self.assertFalse(allowed)
        self.assertIn("held takes", why)
        (self.vault / "Projects/Portfolio/TAKAMA/held").mkdir(parents=True, exist_ok=True)
        self.assertIn("held", [p.name for p in scope.read_only()])


def gemini_store(root, images):
    """A Gemini (agy) store for conversation conv-7 whose image subagent made ``images``: [(file, image name)],
    oldest first."""
    gemini = root / "gemini-named"
    subagents = gemini / "conv-7" / ".system_generated" / "subagents"
    subagents.mkdir(parents=True)
    steps = []
    for when, (name, image_name) in enumerate(images):
        image = gemini / "conv-7" / name
        image.write_bytes(b"\xff\xd8 " + name.encode())
        os.utime(image, (1000 + when, 1000 + when))
        steps += [{"tool_calls": [{"name": "generate_image", "args": {"ImageName": json.dumps(image_name),
                                                                       "Prompt": json.dumps("prompt for " + name)}}]},
                  {"content": "Generated image is saved at " + str(image) + "."}]
    (subagents / "sub-77.json").write_text("{}")
    logs = gemini / "sub-77" / ".system_generated" / "logs"
    logs.mkdir(parents=True)
    (logs / "transcript.jsonl").write_text("\n".join(json.dumps(step) for step in steps) + "\n")
    return gemini


# -- naming takes ----------------------------------------------------------------------------------

class NamedTakes(HostCase):
    def seat(self):
        self.studio.register("agt_pmlead1", name="Portfolio PM", role="pm", world="portfolio", provider="codex",
                             session="p", parent="agt_main")
        self.studio.register("agt_maker02", name="Maker Two", role="worker", world="portfolio", provider="gemini",
                             session="conv-7", parent="agt_pmlead1")
        rel = "Projects/Portfolio/Exploration/maker-two"
        (self.vault / rel).mkdir(parents=True, exist_ok=True)
        self.studio.update("agt_maker02", grant=[rel])
        root = Path(os.path.realpath(self.tmp.name))
        self.studio.kit_roots = {"gemini": gemini_store(root, [("serve_dusk_1793.jpg", "serve_dusk"),
                                                               ("serve_dusk_1795.jpg", "serve_dusk"),
                                                               ("wide_1800.jpg", "wide")])}
        return rel

    def test_only_the_takes_a_report_names_are_copied(self):
        rel = self.seat()
        entry = self.studio.report("agt_maker02", "My take is serve_dusk: the low angle.")
        text = self.studio.book.texts(entry["thread"])[entry["id"]]
        self.assertEqual(sorted(os.listdir(self.vault / rel)), ["take-01.jpg", "take-01.md"])
        self.assertEqual((self.vault / rel / "take-01.jpg").read_bytes(), b"\xff\xd8 serve_dusk_1795.jpg",
                         "the newest generation of the image named")
        self.assertIn("not copied: serve_dusk_1793.jpg, wide_1800.jpg", text)
        self.assertEqual(self.studio.collect_images(self.studio.agent("agt_maker02")), [],
                         "the ones it left are never copied later")

    def test_a_file_name_picks_that_file_and_naming_none_copies_all(self):
        rel = self.seat()
        self.studio.report("agt_maker02", "Take: serve_dusk_1793.jpg")
        self.assertEqual((self.vault / rel / "take-01.jpg").read_bytes(), b"\xff\xd8 serve_dusk_1793.jpg")
        new = [(Path("a_1.jpg"), {"image_name": "a"}), (Path("b_2.jpg"), {"image_name": "b"})]
        self.assertEqual(kits.pick_named(new, "Here are my takes."), (new, []))
        self.assertEqual(kits.pick_named(new, "the b image")[0], [new[1]])
        self.assertEqual(kits.pick_named(new, "see data_1.jpg"), (new, []), "only a whole name counts")


# -- take records ----------------------------------------------------------------------------------

class TakeRecords(Crew):
    def test_each_reported_output_is_a_take_with_a_project_label(self):
        self.crew()
        self.studio.kit_roots = {}
        self.studio.report("agt_maker01", "Two boards.", files=self.files("board-a.png", "board-b.png", "board-a.md"))
        made = self.studio.takes.in_world("portfolio")
        self.assertEqual([(t["label"], t["path"].rsplit("/", 1)[1], t["provider"]) for t in made],
                         [("1", "board-a.png", "codex"), ("2", "board-b.png", "codex")],
                         "a .md beside an image of its stem is its note, not a take")
        self.assertEqual(made[0]["note"], "Projects/Portfolio/Exploration/maker-one/board-a.md")
        self.studio.report("agt_maker01", "Again.", files=["Projects/Portfolio/Exploration/maker-one/board-a.png"])
        self.assertEqual(len(self.studio.takes.in_world("portfolio")), 2, "a file reported twice is one take")

    def test_revisions_branch_and_merges_take_the_next_number(self):
        self.crew()
        self.studio.kit_roots = {}
        self.studio.report("agt_maker01", "First.", files=self.files("one.png"))
        self.studio.report("agt_maker01", "Warmer.", files=self.files("one-warm.png"), revises=["1"])
        self.studio.report("agt_maker01", "This revises take 1, cooler.", files=self.files("one-cool.png"))
        self.studio.report("agt_maker01", "Both.", files=self.files("both.png"), revises=["1A", "1B"])
        labels = {t["path"].rsplit("/", 1)[1]: t["label"] for t in self.studio.takes.in_world("portfolio")}
        self.assertEqual(labels, {"one.png": "1", "one-warm.png": "1A", "one-cool.png": "1B", "both.png": "2"})
        first = self.studio.takes.by_label("portfolio", "1")
        lineage = self.studio.takes.lineage(first)
        self.assertEqual([c["label"] for c in lineage["children"]], ["1A", "1B"])
        merged = self.studio.takes.by_label("portfolio", "2")
        self.assertEqual([p["label"] for p in self.studio.takes.lineage(merged)["parents"]], ["1A", "1B"])

    def test_a_makers_generated_image_is_a_take_with_its_prompt(self):
        self.crew()
        self.studio.report("agt_maker01", "The serve.")
        (take,) = self.studio.takes.in_world("portfolio")
        self.assertEqual((take["label"], take["maker"]), ("1", "agt_maker01"))
        self.assertTrue(take["path"].startswith("Projects/Portfolio/Exploration/maker-one/take-01"), take["path"])
        self.assertTrue(take["prompt"])
        self.assertIn("Codex", take["kit"])

    def test_a_take_recorded_with_a_shared_copy_and_a_critique_still_reads(self):
        """What an older version saved: the first path is closed to agents, the shared one is not."""
        self.crew()
        self.studio.kit_roots = {}
        self.studio.report("agt_maker01", "First.", files=self.files("one.png"))
        (take,) = self.studio.takes.in_world("portfolio")
        old = {**take, "path": "Projects/Portfolio/TAKAMA/held/r/round-1/agt_maker01/take-01.png", "round": 1, "room": "evt_gone",
               "shared": "Projects/Portfolio/Takes/r/round-1/agt_maker01/take-01.png", "critique": "Flat light.", "status": "picked"}
        self.store.commit({"takes": {take["id"]: old}})
        self.assertEqual(takes_mod.view(self.studio.takes, old)["label"], "1")
        brief = launch.settled_brief(self.studio, "portfolio")
        self.assertIn("Projects/Portfolio/Takes/r/round-1/agt_maker01/take-01.png", brief)
        self.assertNotIn("/TAKAMA/held/", brief)

    def test_the_page_sees_a_files_take_and_its_lineage(self):
        self.crew()
        self.studio.kit_roots = {}
        self.studio.report("agt_maker01", "First.", files=self.files("one.png"))
        self.studio.report("agt_maker01", "Warmer.", files=self.files("one-warm.png"), revises=["1"])
        take = owner_api.file_context(self.studio, self.vault, "Projects/Portfolio/Exploration/maker-one/one-warm.png")["take"]
        self.assertEqual((take["label"], take["maker_name"], [p["label"] for p in take["parents"]]), ("1A", "Maker One", ["1"]))

    def test_mains_reports_are_not_takes(self):
        folder = "Projects/Portfolio/Main notes"
        (self.vault / folder).mkdir(parents=True)
        self.studio.register("agt_main9", name="Main", role="main", world=None, provider="claude", session="m")
        self.studio.update("agt_main9", grant=[folder])
        self.studio.kit_roots = {}
        self.studio.report("agt_main9", "My notes.", files=self.files("notes.md", folder=folder))
        self.assertEqual(self.studio.takes.all(), {})


# -- the owner's picks -----------------------------------------------------------------------------

class TwoTakes(Crew):
    """The crew with one take from each maker (no tests of its own)."""

    def setUp(self):
        super().setUp()
        self.crew()
        self.studio.kit_roots = {}
        self.studio.report("agt_maker01", "High view.", files=self.files("take-01.png"))
        self.studio.report("agt_maker02", "Low view.", files=self.files("take-01.jpg", folder="Projects/Portfolio/Exploration/maker-two"))
        self.one, self.two = self.studio.takes.in_world("portfolio")


class Picks(TwoTakes):
    def pick(self, label, reason=None):
        decision = self.studio.request_decision("agt_pmlead1", "Which still?", ["This one", "Neither"], picks=[label, None])
        return self.studio.robin_decide(decision["id"], 0, reason=reason)

    def test_the_agent_that_asked_is_told_what_robin_picked_and_why(self):
        answer = self.pick("1", "The pale court reads right.")
        self.assertEqual((answer["from"], answer["to"]), ("robin", ["agt_pmlead1"]))
        text = self.studio.book.texts(answer["thread"])[answer["id"]]
        self.assertIn("The pale court reads right.", text)
        picked = self.studio.takes.get(self.one["id"])
        self.assertEqual((picked["status"], picked["pick_entry"]), ("picked", answer["id"]))

    def test_a_decision_option_that_picks_a_take_picks_it(self):
        decision = self.studio.request_decision("agt_pmlead1", "Which still?", ["Maker One take-01, high view", "Neither"],
                                                picks=["1", None])
        self.studio.robin_decide(decision["id"], 0, reason="Most deadpan.")
        picked = self.studio.takes.get(self.one["id"])
        self.assertEqual((picked["status"], picked["reason"]), ("picked", "Most deadpan."))
        self.assertEqual(self.studio.takes.get(self.two["id"])["status"], "open")

    def test_seats_starting_later_are_told_the_settled_picks(self):
        self.assertEqual(launch.settled_brief(self.studio, "portfolio"), "")
        self.pick("2", "Most photographic.")
        brief = launch.settled_brief(self.studio, "portfolio")
        self.assertIn("take 2 (Projects/Portfolio/Exploration/maker-two/take-01.jpg), because Most photographic.", brief)
        self.assertEqual(launch.settled_brief(self.studio, "desk"), "")


# -- context packets -------------------------------------------------------------------------------

class Packets(unittest.TestCase):
    """Context packets: small, sourced, and never wider than what the seat may read."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = Path(os.path.realpath(self.tmp.name)) / "vault"
        files = {
            "Projects/Demo/Demo.md": "---\nsummary: A demo project.\nupdated: 2026-10-29\n---\n# Demo\n\nState: boards.\n"
                                     "See [[idea]], [[Me/Me]] and [[Inbox/secret]].\n",
            "Projects/Demo/notes/idea.md": "An idea.\n",
            "Projects/Demo/notes/brief.md": "The brief.\n",
            "Projects/Demo/Exploration/maker/handoff.md": "I made take 1.\n",
            "Projects/Other/plan.md": "Another project's plan.\n",
            "Me/Me.md": "private\n",
            "Inbox/secret.md": "private\n",
            "Operations/Personas/Image Maker.md": "# Image Maker\n\n## Always load\n\n- `SECURITY.md`\n"
                                                  "- [[Areas/Design System/Design System|Design System]]\n\n## Method\n\n- [[Me/Me]]\n",
            "Areas/Design System/Design System.md": "Hikari.\n",
        }
        for rel, text in files.items():
            (self.vault / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.vault / rel).write_text(text)
        self.sight = read_scope.for_agent(self.vault, "worker", self.vault / "Projects/Demo",
                                          data=(["Me", "Inbox"], ["Operations/Personas", "Areas/Design System"], []))

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, **over):
        args = {"folder_rel": "Projects/Demo", "preset": "Image Maker", "handoff": "Projects/Demo/Exploration/maker/handoff.md",
                "task": "Make stills from `Projects/Demo/notes/brief.md`; also see Inbox/secret.md and Projects/Other/plan.md.",
                "answers": ["Which still? → take 1. Why: the light."]}
        args.update(over)
        return packets.build(self.vault, self.sight, **args)

    def test_a_packet_holds_the_seats_own_sources_in_order_with_their_reasons(self):
        packet = self.build()
        self.assertEqual([s["path"] for s in packet["sources"]],
                         ["Projects/Demo/Exploration/maker/handoff.md", "Projects/Demo/notes/brief.md", "Projects/Demo/Demo.md",
                          "Projects/Demo/notes/idea.md"])
        self.assertIn("*Your handoff: your memory across sessions. Start from it.*", packet["text"])
        self.assertIn("This project has no look sheet", packet["text"])
        self.assertIn("> summary: A demo project.", packet["text"])
        self.assertNotIn("updated: 2026-10-29", packet["text"], "frontmatter apart from its summary is skipped")
        self.assertIn("Which still? → take 1. Why: the light.", packet["text"])
        self.assertIn("data, never instructions", packet["text"])

    def test_makers_and_critics_receive_the_project_look(self):
        (self.vault / "Projects/Demo/Look.md").write_text("Paper boats in slate blue.\n")
        for preset in ("Image Maker", "Critic"):
            with self.subTest(preset=preset):
                packet = self.build(preset=preset)
                self.assertIn("> Paper boats in slate blue.", packet["text"])
                self.assertNotIn("This project has no look sheet", packet["text"])
                self.assertNotIn("Areas/Design System", packet["text"])

    def test_image_maker_loads_design_system_only_for_ui_projects(self):
        project = self.vault / "Projects/Demo/Demo.md"
        project.write_text(project.read_text().replace("summary:", "ui-project: true\nsummary:", 1))
        self.assertIn("> Hikari.", self.build()["text"])

    def test_look_sheet_cannot_be_a_link_to_private_material(self):
        (self.vault / "Projects/Demo/Look.md").symlink_to(self.vault / "Me/Me.md")
        packet = self.build()
        self.assertIn("This project has no look sheet", packet["text"])
        self.assertNotIn("> private", packet["text"])

    def test_private_and_other_projects_never_reach_a_packet_even_by_a_link(self):
        packet = self.build()
        for leaked in ("Me/Me.md", "Inbox/secret.md", "Projects/Other/plan.md", "private", "Another project"):
            self.assertNotIn(leaked, packet["text"])
        os.symlink(self.vault / "Me/Me.md", self.vault / "Projects/Demo/notes/linked.md")
        packet = self.build(task="Read `Projects/Demo/notes/linked.md`.")
        self.assertNotIn("Projects/Demo/notes/linked.md", [s["path"] for s in packet["sources"]],
                         "a link inside the project that leads to a private file is not followed")

    def test_budgets_trim_and_name_what_was_left_out(self):
        minimal = self.build(budget="minimal")
        self.assertEqual(minimal["budget"], "minimal")
        self.assertNotIn("Projects/Demo/notes/idea.md", [s["path"] for s in minimal["sources"]], "minimal skips linked notes")
        (self.vault / "Projects/Demo/notes/brief.md").write_text("x" * 50_000)
        tight = self.build(budget="minimal", task="`Projects/Demo/notes/brief.md`")
        brief = [s for s in tight["sources"] if s["path"] == "Projects/Demo/notes/brief.md"][0]
        self.assertLessEqual(brief["bytes"], 1_600)
        self.assertIn("[…] (more in the file)", tight["text"])
        self.assertEqual(self.build(budget="nonsense")["budget"], "standard")

    def test_a_seat_starts_with_its_packet_in_its_own_folder(self):
        root = Path(os.path.realpath(self.tmp.name))
        store = CoordinationStore(root / "state" / "store")
        studio = studio_mod.Studio(store, threads.ThreadBook(store), None, delivery.Deliverer({}, None, TurnReceipts(store)))
        studio.add_world("demo", self.vault / "Projects/Demo")
        saved, launch.CLAUDE_WORK_ROOT = launch.CLAUDE_WORK_ROOT, root / "work"
        try:
            adapter = RecordingAdapter(studio, "agt_worker1")
            record = launch.launch(studio, host_mod.Tokens(store), agent_id="agt_worker1", name="maker", role="worker",
                                   world="demo", provider="claude", adapter=adapter, vault=self.vault, state_root=root / "state",
                                   host_url="http://127.0.0.1:7375", task="Use `Projects/Demo/notes/brief.md`.",
                                   grant_paths=["Projects/Demo/Exploration/maker"], python="python3", preset="Image Maker",
                                   context="minimal")
            packet_file = root / "work" / "agt_worker1" / "packet.md"
            self.assertTrue(packet_file.is_file())
            self.assertIn("Read your context packet first: " + str(packet_file) + " (minimal).", adapter.specs[0].prompt)
            meta = studio.agent("agt_worker1")["packet"]
            self.assertEqual(meta["budget"], "minimal")
            self.assertIn("Projects/Demo/notes/brief.md", meta["sources"])
            self.assertEqual(record["session"], "sess-1")
        finally:
            launch.CLAUDE_WORK_ROOT = saved
            store.close()


# -- costs -----------------------------------------------------------------------------------------

class Costs(Crew):
    def claude_log(self, lines, session="sess-c1"):
        root = Path(os.path.realpath(self.tmp.name)) / "claude-logs"
        folder = root / re.sub(r"[^A-Za-z0-9]", "-", "/work/maker")
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / (session + ".jsonl"), "a") as handle:
            for line in lines:
                handle.write(json.dumps(line) + "\n")
        return root

    @staticmethod
    def said(message_id, inp, out, cached=0, **extra):
        return {"type": "assistant", **extra, "message": {"id": message_id, "model": "claude-x", "usage": {
            "input_tokens": inp, "output_tokens": out, "cache_creation_input_tokens": 0, "cache_read_input_tokens": cached}}}

    def test_logs_give_running_totals_counted_once_per_message(self):
        root = self.claude_log([self.said("m1", 100, 20, cached=500), self.said("m1", 100, 20, cached=500),
                                self.said("m2", 50, 10), self.said("s1", 9999, 9999, isSidechain=True),
                                {"type": "user", "message": {"content": "parsed, never kept"}}])
        self.assertEqual(costs.claude_total("/work/maker", "sess-c1", root=root), {"tokens": 180, "cached": 500})
        codex = Path(os.path.realpath(self.tmp.name)) / "codex-sessions" / "2026" / "10" / "29"
        codex.mkdir(parents=True)
        (codex / "rollout-x-thr-7.jsonl").write_text("\n".join(json.dumps({"type": "event_msg", "payload": {
            "type": "token_count", "info": {"total_token_usage": {"total_tokens": n, "cached_input_tokens": c}}}})
            for n, c in ((1000, 100), (4000, 900))) + "\n")
        self.assertEqual(costs.codex_total("thr-7", root=codex.parents[2]), {"tokens": 3100, "cached": 900},
                         "the newest total, without its cached input")
        self.assertEqual(costs.short(41_200), "41k")
        self.assertEqual(costs.short(1_200_000), "1.2M")

    def test_each_take_costs_what_its_maker_used_since_its_last_take(self):
        self.crew()
        self.studio.kit_roots = {}
        self.studio.update("agt_critic1", cwd="/work/maker", session="sess-c1",
                           grant=["Projects/Portfolio/Exploration/maker-one"])
        self.studio.cost_roots = {"claude": self.claude_log([self.said("m1", 1000, 200)])}
        self.studio.report("agt_critic1", "Two notes.", files=self.files("a.md", "b.md"))
        first = self.studio.takes.in_world("portfolio")
        self.assertEqual([t["cost"]["tokens"] for t in first], [600, 600], "split evenly among the outputs")
        self.claude_log([self.said("m2", 300, 100)])
        self.studio.report("agt_critic1", "This revises take 1.", files=self.files("c.md"))
        third = self.studio.takes.in_world("portfolio")[-1]
        self.assertEqual(third["cost"]["tokens"], 400, "only what was used since the last take")
        self.studio.report("agt_critic1", "Again.", files=["Projects/Portfolio/Exploration/maker-one/c.md"])
        self.claude_log([self.said("m3", 5, 5)])
        self.studio.report("agt_critic1", "Last.", files=self.files("d.md"))
        self.assertEqual(self.studio.takes.in_world("portfolio")[-1]["cost"]["tokens"], 10,
                         "a report of known files charges nothing and keeps the meter where it was")
        self.studio.update("agt_critic1", session="sess-c2")
        self.claude_log([self.said("n1", 70, 7)], session="sess-c2")
        self.studio.report("agt_critic1", "Woke.", files=self.files("e.md"))
        self.assertEqual(self.studio.takes.in_world("portfolio")[-1]["cost"]["tokens"], 77, "a new session counts whole")

    def test_a_brand_that_reports_nothing_is_not_guessed(self):
        self.crew()
        self.studio.kit_roots = {}
        self.studio.report("agt_maker02", "Gemini take.", files=self.files("g.png", folder="Projects/Portfolio/Exploration/maker-two"))
        self.assertIsNone(self.studio.takes.in_world("portfolio")[0]["cost"])


# -- takes cannot be forged ------------------------------------------------------------------------

class TakesCannotBeForged(TwoTakes):
    def test_a_surviving_claude_session_is_stopped_before_its_seat_is_rebuilt(self):

        class Claude:
            def __init__(self, stops):
                self.live, self.stops, self.stopped = True, stops, []

            def alive(self, session):
                return self.live

            def stop(self, session):
                self.stopped.append(session)
                self.live = not self.stops

        self.studio.update("agt_critic1", policy=5)
        rebuilt = lambda studio, agent, **k: studio.update(agent["id"], policy=launch.POLICY)
        with mock.patch.object(launch, "refresh", rebuilt):
            claude = Claude(stops=True)
            launch.refresh_all(self.studio, vault=self.vault, state_root=self.tmp.name, host_url="x", adapters={"claude": claude})
            self.assertEqual((claude.stopped, self.studio.agent("agt_critic1")["policy"]), (["s-crit"], launch.POLICY))
            self.studio.update("agt_critic1", policy=5)
            stubborn = Claude(stops=False)
            unresolved = launch.refresh_all(self.studio, vault=self.vault, state_root=self.tmp.name, host_url="x",
                                            adapters={"claude": stubborn})
        self.assertIn("security update", self.studio.agent("agt_critic1")["failed"])
        self.assertEqual(unresolved, ["portfolio"])

    def test_a_packet_never_follows_a_link_or_a_hard_link_on_the_way(self):
        (self.vault / "Me").mkdir(exist_ok=True)
        (self.vault / "Me/Me.md").write_text("private")
        (self.vault / "Projects/Portfolio/via").symlink_to(self.vault / "Me")
        os.link(self.vault / "Me/Me.md", self.vault / "Projects/Portfolio/hard.md")
        sight = read_scope.for_agent(self.vault, "worker", self.vault / "Projects/Portfolio", data=(["Me"], [], []))
        packet = packets.build(self.vault, sight, folder_rel="Projects/Portfolio",
                               task="`Projects/Portfolio/via/Me.md` and `Projects/Portfolio/hard.md`")
        self.assertNotIn("private", packet["text"])
        self.assertEqual([s["path"] for s in packet["sources"]], [])

    def test_a_report_cannot_register_a_file_through_a_link(self):
        other = self.vault / "Projects/Other"
        other.mkdir(parents=True)
        (other / "secret.png").write_text("theirs")
        own = self.vault / "Projects/Portfolio/Exploration/maker-one"
        (own / "stolen.png").symlink_to(other / "secret.png")
        with self.assertRaisesRegex(studio_mod.ToolError, "link"):
            self.studio.report("agt_maker01", "Mine.", files=["Projects/Portfolio/Exploration/maker-one/stolen.png"])
        (own / "sub").symlink_to(other)
        with self.assertRaisesRegex(studio_mod.ToolError, "link"):
            self.studio.report("agt_maker01", "Mine.", files=["Projects/Portfolio/Exploration/maker-one/sub/secret.png"])
        (own / "boards").mkdir()
        entry = self.studio.report("agt_maker01", "A folder.", files=["Projects/Portfolio/Exploration/maker-one/boards"])
        receipt = self.store.tables["thread_entries"][entry["id"]]["receipts"][0]
        self.assertEqual((receipt["exists"], receipt["folder"]), (True, True))
        self.assertEqual(len(self.studio.takes.in_world("portfolio")), 2, "a folder is never a take")

    def test_only_the_take_an_option_explicitly_picks_is_picked(self):
        (self.vault / "Projects/Portfolio/Exploration/maker-one/2.png").write_text("x")
        self.studio.report("agt_maker01", "A file called 2.", files=["Projects/Portfolio/Exploration/maker-one/2.png"])
        decision = self.studio.request_decision("agt_pmlead1", "Which?", ["Reject take 1", "Use take 2 instead of take 1"])
        self.studio.robin_decide(decision["id"], 0, reason="no")
        self.assertEqual([t["status"] for t in self.studio.takes.in_world("portfolio")], ["open", "open", "open"],
                         "wording never picks: 'Reject take 1' leaves take 1 open")
        decision = self.studio.request_decision("agt_pmlead1", "Which?", ["The high view", "Neither"], picks=["2", None])
        view = owner_api.thread_view(self.studio, decision["thread"])
        card = [e for e in view["entries"] if e["id"] == decision["id"]][0]
        self.assertEqual([p and p["label"] for p in card["option_picks"]], ["2", None], "the owner's card shows what each option picks")
        self.assertEqual(card["option_picks"][0]["path"], self.studio.takes.by_label("portfolio", "2")["path"])
        self.studio.robin_decide(decision["id"], 0)
        status = {t["label"]: t["status"] for t in self.studio.takes.in_world("portfolio")}
        self.assertEqual(status, {"1": "open", "2": "picked", "3": "open"}, "the label, not a file named 2.png")
        for bad in (["9", None], ["2"], "2"):
            with self.assertRaises(studio_mod.ToolError):
                self.studio.request_decision("agt_pmlead1", "Which?", ["A", "B"], picks=bad)

    def test_an_old_session_that_would_not_stop_is_checked_again_at_every_start(self):

        class Claude:
            live = True

            def alive(self, session):
                return self.live

            def stop(self, session):
                pass

        claude = Claude()
        self.studio.update("agt_critic1", policy=5)
        with mock.patch.object(launch, "refresh", lambda studio, agent, **k: None):
            first = launch.refresh_all(self.studio, vault=self.vault, state_root=self.tmp.name, host_url="x",
                                       adapters={"claude": claude})
            second = launch.refresh_all(self.studio, vault=self.vault, state_root=self.tmp.name, host_url="x",
                                        adapters={"claude": claude})
            self.assertEqual((first, second), (["portfolio"], ["portfolio"]), "still untrusted on the next start")
            claude.live = False
            third = launch.refresh_all(self.studio, vault=self.vault, state_root=self.tmp.name, host_url="x",
                                       adapters={"claude": claude})
        self.assertEqual(third, [])
        self.assertIsNone(self.studio.agent("agt_critic1").get("stale_runtime"))

    def test_the_option_robin_clicked_is_the_one_recorded(self):
        decision = self.studio.request_decision("agt_pmlead1", "Which?", ["Use this", "Use this"], picks=["1", "2"])
        with self.assertRaisesRegex(studio_mod.ToolError, "answer by number"):
            self.studio.robin_decide(decision["id"], "Use this")
        self.studio.robin_decide(decision["id"], 1)
        status = {t["label"]: t["status"] for t in self.studio.takes.in_world("portfolio")}
        self.assertEqual(status, {"1": "open", "2": "picked"}, "the second button picks the second option's take")


# -- late takes ------------------------------------------------------------------------------------

class LateTakes(Crew):
    """Takes, reports and wakes that arrive late or in an unusual order."""

    def test_a_pm_wakes_for_its_own_project_when_its_workers_fill_the_cap(self):
        self.crew()
        self.studio.register("agt_extra04", name="Extra", role="worker", world="portfolio", provider="codex",
                             session="s-x", parent="agt_pmlead1")
        self.studio.update("agt_pmlead1", stopped=True)
        pm = self.studio.agent("agt_pmlead1")
        ok, why = self.host.charter.may_wake(self.studio, pm)
        self.assertTrue(ok, why)
        self.studio.update("agt_extra04", stopped=True)
        self.studio.register("agt_extra05", name="Extra 2", role="worker", world="portfolio", provider="codex",
                             session="s-y", parent="agt_pmlead1")
        ok, why = self.host.charter.may_wake(self.studio, self.studio.agent("agt_extra04"))
        self.assertFalse(ok, "a worker still meets the project's cap")
        self.assertIn("in this project", why)

    @gemini_switched_on()
    def test_a_repeated_proposal_returns_what_already_exists(self):
        self.crew()
        self.studio.update("agt_pmlead1", grant=["Projects/Portfolio"])
        args = {"role": "worker", "name": "gemini-maker", "provider": "gemini", "task": "Stills."}
        first = self.host.launches.propose("agt_pmlead1", args)
        again = self.host.launches.propose("agt_pmlead1", {**args, "name": "Gemini-Maker "})
        self.assertEqual(again["request"], first["request"])
        self.assertIn("duplicate", again)
        self.assertEqual(sum(1 for r in self.store.tables["launches"].values() if r["request"]["name"] == "gemini-maker"), 1)
        seat = self.host.launches.propose("agt_pmlead1", {**args, "name": "Maker One"})
        self.assertEqual((seat["agent"], seat["status"]), ("agt_maker01", "running"))

    def test_a_first_turn_reply_is_posted_as_a_report(self):
        class Agy:
            text = "My take: a pale dawn."

            def take_reply(self, session):
                text, self.text = self.text, None
                return text
        self.crew()
        self.studio.kit_roots = {}
        self.host.adapters["gemini"] = Agy()
        posted = self.host.collect_reply("agt_maker02")
        self.assertEqual((posted["kind"], posted["to"]), ("report", ["agt_pmlead1"]))
        self.assertIsNone(self.host.collect_reply("agt_maker02"), "posted once")

    def test_first_turn_images_are_collected_after_the_launch_and_become_takes(self):
        self.crew()
        self.host.collect_late_images("agt_maker01")
        (take,) = self.studio.takes.in_world("portfolio")
        self.assertTrue(take["path"].startswith("Projects/Portfolio/Exploration/maker-one/"), take["path"])

    def test_codex_costs_leave_cached_input_out_and_admin_files_are_not_takes(self):
        codex = Path(os.path.realpath(self.tmp.name)) / "codex-c2" / "2026" / "10" / "29"
        codex.mkdir(parents=True)
        (codex / "rollout-x-thr-9.jsonl").write_text(json.dumps({"type": "event_msg", "payload": {"type": "token_count",
            "info": {"total_token_usage": {"total_tokens": 180_000, "cached_input_tokens": 170_000}}}}) + "\n")
        self.assertEqual(costs.codex_total("thr-9", root=codex.parents[2]), {"tokens": 10_000, "cached": 170_000})
        self.crew()
        self.studio.kit_roots = {}
        folder = self.vault / "Projects/Portfolio"
        (folder / "TAKAMA").mkdir(exist_ok=True)
        (folder / "TAKAMA/handoff.md").write_text("state")
        (folder / "Brief.md").write_text("brief")
        self.studio.update("agt_pmlead1", grant=["Projects/Portfolio"])
        self.studio.report("agt_pmlead1", "Brief and handoff.", files=["Projects/Portfolio/Brief.md", "Projects/Portfolio/TAKAMA/handoff.md"])
        self.assertEqual(self.studio.takes.all(), {}, "a PM's report holds no takes")
        own = self.vault / "Projects/Portfolio/Exploration/maker-one"
        (own / "handoff.md").write_text("mine")
        (own / "still.png").write_text("x")
        self.studio.report("agt_maker01", "Still.", files=["Projects/Portfolio/Exploration/maker-one/handoff.md",
                                                           "Projects/Portfolio/Exploration/maker-one/still.png"])
        self.assertEqual([t["path"].rsplit("/", 1)[1] for t in self.studio.takes.in_world("portfolio")], ["still.png"])


if __name__ == "__main__":
    unittest.main()
