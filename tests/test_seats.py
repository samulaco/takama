"""Seats from start to rest: the startup check, messages between steps, wakes, generated images, and each brand's hooks."""
import io
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from core import kits
from studio import launch
from agents import providers
import takama_step
from core import vault_home
from studio import studio as studio_mod
from server import owner_api
import takama_mcp
from agents import read_scope
from agents import grants
import takama_agy_hooks
from host_case import HostCase
from test_provider_registry import gemini_switched_on


# -- the startup check -----------------------------------------------------------------------------

class StartupCheck(HostCase):
    def test_brands_not_ready_are_named_on_the_activity_line(self):
        self.codex.readiness = lambda: {"signed_in": True, "detail": None}
        status = self.host.check_roster()
        self.assertTrue(status["codex"]["installed"])
        self.assertFalse(status["claude"]["installed"])
        line = [t for t in self.activity() if t.startswith("Brands not ready")]
        self.assertEqual(len(line), 1)
        self.assertIn("Claude (not installed)", line[0])
        self.assertNotIn("Codex", line[0])

    def test_a_switched_off_brand_is_not_on_the_roster_or_in_the_startup_check(self):
        self.host.adapters["gemini"] = providers.AgyCLI(run=lambda *a, **k: Done(0, ""), binary="/bin/agy")
        status = self.host.check_roster()
        self.assertNotIn("gemini", status)
        self.assertNotIn("gemini", [b["provider"] for b in self.host.roster()["brands"]])
        self.assertFalse([t for t in self.activity() if "Gemini" in t], "no line about a brand that is off")
        with self.assertRaises(studio_mod.ToolError):
            self.propose_pm(provider="gemini")

    def test_switching_gemini_on_brings_it_back_into_the_roster_and_the_check(self):
        self.host.adapters["gemini"] = providers.AgyCLI(run=lambda *a, **k: Done(0, ""), binary="/bin/agy")
        with gemini_switched_on():
            status = self.host.check_roster()
            self.assertIn("gemini", status)
            self.assertIn("gemini", [b["provider"] for b in self.host.roster()["brands"]])

    def test_a_paused_brand_is_visible_and_not_counted_as_not_ready(self):
        self.codex.readiness = lambda: {"signed_in": True, "detail": None}
        self.host.adapters["hermes"] = providers.HermesCLI(run=lambda *a, **k: Done(0, ""), binary="/bin/hermes",
                                                           toolless_verified=False)
        self.host.check_roster()
        line = [t for t in self.activity() if t.startswith("Brands not ready")]
        self.assertEqual(len(line), 1)
        self.assertNotIn("Hermes", line[0])
        hermes = {b["provider"]: b for b in self.host.roster()["brands"]}["hermes"]
        self.assertEqual(hermes["paused"], "it is switched off in providers.json")
        self.assertFalse(hermes["ready"])
        claude = {b["provider"]: b for b in self.host.roster()["brands"]}["claude"]
        self.assertIsNone(claude["paused"])

    def test_a_signed_out_brand_cannot_be_proposed(self):
        self.codex.readiness = lambda: {"signed_in": False, "detail": "Codex is signed out: run codex login"}
        self.host.check_roster()
        with self.assertRaises(studio_mod.ToolError) as ctx:
            self.propose_pm()
        self.assertIn("signed out", str(ctx.exception))

    def test_an_unknown_answer_does_not_block_a_brand(self):
        self.codex.readiness = lambda: {"signed_in": None, "detail": "no sign-in check"}
        self.host.check_roster()
        self.assertEqual(self.propose_pm()["status"], "launching")

    def test_a_failing_check_never_stops_the_start(self):
        def broken():
            raise RuntimeError("boom")
        self.codex.readiness = broken
        self.assertIsNone(self.host.check_roster()["codex"]["signed_in"])

    @gemini_switched_on()
    def test_the_roster_tool_shows_strengths_cost_and_the_charter(self):
        self.codex.readiness = lambda: {"signed_in": True, "detail": None}
        self.host.check_roster()
        brands = {b["provider"]: b for b in self.host.call_tool("agt_main", "roster", {})["brands"]}
        self.assertTrue(brands["codex"]["ready"])
        self.assertFalse(brands["claude"]["ready"], "not installed in this fixture")
        self.assertEqual(brands["hermes"]["cost"], "pay-per-use")
        self.assertTrue(brands["codex"]["no_card"])
        self.assertIn("strengths", brands["gemini"])
        self.assertIn("roster", self.host.robin_state())


# -- messages during a turn ------------------------------------------------------------------------

class MidTurn(HostCase):
    def test_a_message_reaches_a_working_seat_once(self):
        self.studio.update("agt_main", busy=True)
        entry = self.studio.robin_post(self.studio.desk_thread(), "Also make the title gold.")
        got = self.studio.inbox("agt_main")
        self.assertEqual([m["id"] for m in got["messages"]], [entry["id"]])
        self.assertEqual(got["messages"][0]["text"], "Also make the title gold.")
        self.assertEqual(got["messages"][0]["from_name"], "Robin")
        self.assertEqual(self.studio.inbox("agt_main")["messages"], [], "handed over once")
        consumed = self.store.tables.get("consumed", {})
        self.assertTrue(consumed.get("agt_main:" + entry["id"]), "the pump acks it instead of waking Main again")

    def test_a_seat_never_gets_its_own_messages_or_others_mail(self):
        self.studio.register("agt_pm", name="Portfolio PM", role="pm", world="portfolio", provider="codex",
                             session="p", parent="agt_main")
        self.studio.robin_post(self.studio.desk_thread(), "For Main only.")
        self.assertEqual(self.studio.inbox("agt_pm")["messages"], [])

    def test_one_step_carries_a_bounded_amount_of_text(self):
        for i in range(3):
            self.studio.robin_post(self.studio.desk_thread(), str(i) * 3000)
        got = self.studio.inbox("agt_main")
        self.assertEqual(len(got["messages"]), 1)
        self.assertEqual(got["more"], 2)
        self.assertEqual(len(self.studio.inbox("agt_main")["messages"]), 1, "the rest arrives at later steps")

    @gemini_switched_on()
    def test_the_page_sees_how_far_robins_message_got(self):
        entry = self.studio.robin_post(self.studio.desk_thread(), "Warmer, please.")
        view = [e for e in owner_api.thread_view(self.studio, self.studio.desk_thread())["entries"] if e["id"] == entry["id"]][0]
        self.assertEqual(view["delivery"].get("agt_main"), "enqueued")
        self.studio.inbox("agt_main")
        view = [e for e in owner_api.thread_view(self.studio, self.studio.desk_thread())["entries"] if e["id"] == entry["id"]][0]
        self.assertEqual(view["delivery"]["agt_main"], "read")
        roster = {b["provider"]: b for b in self.host.roster()["brands"]}
        self.assertEqual(roster["gemini"]["roles"], ["worker"])

    def test_the_live_line_shows_only_while_the_seat_works(self):
        self.studio.step("agt_main", "Read · Projects/Portfolio/Portfolio.md")
        main = [a for a in self.host.robin_state()["agents"] if a["id"] == "agt_main"][0]
        self.assertIsNone(main["doing"], "idle: no live line")
        self.studio.update("agt_main", busy=True)
        main = [a for a in self.host.robin_state()["agents"] if a["id"] == "agt_main"][0]
        self.assertEqual(main["doing"]["text"], "Read · Projects/Portfolio/Portfolio.md")


# -- personas --------------------------------------------------------------------------------------

class Personas(HostCase):
    def worker(self, **over):
        self.studio.register("agt_pm", name="Portfolio PM", role="pm", world="portfolio", provider="codex",
                             session="p", parent="agt_main")
        self.studio.update("agt_pm", grant=["Projects/Portfolio"])
        args = {"role": "worker", "name": "Critic One", "provider": "codex", "task": "Critique the takes.",
                "persona": "Critic"}
        args.update(over)
        return self.host.call_tool("agt_pm", "propose_agent", args)

    def test_a_pm_gives_its_worker_a_persona(self):
        self.assertEqual(self.worker()["status"], "launching")
        self.settle(lambda: any(a.get("preset") == "Critic" for a in self.studio.agents().values()))
        seat = [a for a in self.studio.agents().values() if a["name"] == "Critic One"][0]
        self.assertEqual(seat["preset"], "Critic")
        self.assertIn("Operations/Personas/Critic.md", self.codex.specs[-1].prompt)

    def test_an_unknown_persona_is_refused(self):
        with self.assertRaises(studio_mod.ToolError) as ctx:
            self.worker(persona="Art God")
        self.assertIn("Image Maker", str(ctx.exception))

    def test_the_tool_offers_exactly_the_personas_the_host_accepts(self):
        tool = [t for t in takama_mcp.TOOLS if t["name"] == "propose_agent"][0]
        self.assertEqual(tuple(tool["inputSchema"]["properties"]["persona"]["enum"]), launch.PRESETS)

    def test_the_persona_files_exist(self):
        root = vault_home.find() / "Operations" / "Personas"
        for name in launch.PRESETS:
            self.assertTrue((root / (name + ".md")).is_file(), name)


# -- wake-ups --------------------------------------------------------------------------------------

class WakeUps(HostCase):
    def test_a_seat_wakes_itself_with_its_note(self):
        self.host.call_tool("agt_main", "wake_me", {"minutes": 20, "note": "Check whether the PM reported."})
        self.assertEqual(self.studio.fire_timers(), 0, "not due yet")
        self.assertEqual(self.studio.fire_timers(now=time.time() + 21 * 60), 1)
        got = self.studio.inbox("agt_main")["messages"]
        self.assertEqual(got[0]["from_name"], "TAKAMA")
        self.assertIn("Check whether the PM reported.", got[0]["text"])
        self.assertEqual(self.studio.fire_timers(now=time.time() + 60 * 60), 0, "fires once")

    def test_one_wake_up_per_seat_and_sane_limits(self):
        self.studio.wake_me("agt_main", 5, "first")
        self.studio.wake_me("agt_main", 30, "second one")
        self.assertEqual(self.store.tables["timers"]["agt_main"]["note"], "second one")
        for minutes, note in ((0, "too soon"), (2000, "too late"), ("x", "not a number"), (5, "")):
            with self.assertRaises(studio_mod.ToolError):
                self.studio.wake_me("agt_main", minutes, note)


# -- a pick's reason -------------------------------------------------------------------------------

class PickWithAReason(HostCase):
    def test_robins_answer_carries_his_reason(self):
        ask = self.studio.request_decision("agt_main", "Which take?", ["Take 1", "Take 2"])
        answer = self.studio.robin_decide(ask["id"], "Take 2", "The low angle reads as tension.")
        self.assertIn("Why: The low angle reads as tension.", answer["text"])
        self.assertEqual(self.store.tables["thread_entries"][answer["id"]]["reason"], "The low angle reads as tension.")


# -- wakes on a chain ------------------------------------------------------------------------------

class WakesOnAChain(HostCase):
    def test_a_seat_waking_itself_meets_the_chain_limit(self):
        self.studio.update("agt_main", stopped=True)
        chain = "evt_chainxyz"
        self.store.commit({"chains": {chain: {"turns": self.studio.deliverer.receipts.limits.chain_turns}}})
        self.store.commit({"timers": {"agt_main": {"agent": "agt_main", "due": 0, "minutes": 5, "note": "again",
                                                   "cause": chain, "hop": 1, "set_at": "x"}}})
        self.studio.fire_timers(now=time.time())
        self.assertTrue(self.studio.agent("agt_main").get("paused", "").startswith("loop limit"))
        self.assertEqual(self.studio.inbox("agt_main")["messages"], [], "nothing posted")

    def test_a_wake_counts_on_its_chain_and_the_new_session_continues_it(self):
        self.studio.update("agt_main", stopped=True)
        self.studio.waker = lambda agent_id, by_robin=False: (True, None)
        self.studio._reach_seat(self.studio.agent("agt_main"), cause="evt_chainabc", hop=2)
        self.assertEqual(self.store.tables["chains"]["evt_chainabc"]["turns"], 1)
        self.assertEqual(self.studio._lineage("agt_main", None), ("evt_chainabc", 3))

    def test_the_inbox_honours_membership_and_pauses(self):
        self.studio.register("agt_pmlead1", name="Portfolio PM", role="pm", world="portfolio", provider="codex",
                             session="p", parent="agt_main")
        room = self.studio.ensure_project_room("portfolio")
        self.studio.robin_post(room, "@Portfolio PM hello")
        self.studio.book.leave(room, "agt_pmlead1")
        self.assertEqual(self.studio.inbox("agt_pmlead1")["messages"], [])
        self.studio.book.join(room, "agt_pmlead1")
        self.studio.book.update(room, paused=True)
        self.assertEqual(self.studio.inbox("agt_pmlead1")["messages"], [])
        self.studio.book.update(room, paused=False)
        self.assertEqual(len(self.studio.inbox("agt_pmlead1")["messages"]), 1)

    def test_a_project_seat_cannot_read_its_conversation_mirrors(self):
        sight = read_scope.for_agent(self.vault, "worker", self.vault / "Projects" / "Portfolio")
        self.assertIn(Path(os.path.realpath(self.vault / "Projects" / "Portfolio")) / "TAKAMA" / "threads", sight.private)


# -- wakes use turns -------------------------------------------------------------------------------

class WakesAreReservedTurns(HostCase):
    def test_a_wake_is_a_reserved_turn_refunded_when_the_seat_does_not_wake(self):
        self.studio.update("agt_main", stopped=True)
        self.studio.waker = lambda agent_id, by_robin=False: (False, "is resting and nothing here can wake it")
        with self.assertRaises(studio_mod.ToolError):
            self.studio._reach_seat(self.studio.agent("agt_main"), cause="evt_chainrefund", hop=1)
        self.assertEqual(self.store.tables.get("chains", {}).get("evt_chainrefund", {}).get("turns", 0), 0, "refunded")
        self.studio.waker = lambda agent_id, by_robin=False: (True, None)
        self.studio._reach_seat(self.studio.agent("agt_main"), cause="evt_chainrefund", hop=1)
        self.assertEqual(self.store.tables["chains"]["evt_chainrefund"]["turns"], 1)
        self.assertFalse(self.studio.deliverer.receipts.open_turns("agt_main"), "the wake turn is closed, not left open")

    def test_a_wake_up_set_in_a_first_session_still_has_a_chain(self):
        self.studio.wake_me("agt_main", 5, "check later")
        self.assertTrue(self.store.tables["timers"]["agt_main"]["cause"].startswith("evt_"))

    def test_the_seats_rate_limit_applies_to_wakes(self):
        self.studio.update("agt_main", stopped=True)
        self.studio.waker = lambda agent_id, by_robin=False: (True, None)
        limit = self.studio.deliverer.receipts.limits.agent_turns
        for i in range(limit):
            self.studio._reach_seat(self.studio.agent("agt_main"), cause="evt_rate" + str(i) + "xx", hop=0)
        with self.assertRaises(studio_mod.ToolError):
            self.studio._reach_seat(self.studio.agent("agt_main"), cause="evt_ratelastxx", hop=0)

    def test_an_ancestor_swapped_for_a_link_is_never_followed(self):
        root = Path(os.path.realpath(self.tmp.name)) / "src"
        (root / "a" / "b").mkdir(parents=True)
        (root / "a" / "b" / "x.png").write_bytes(b"ok")
        self.assertEqual(kits._read_image(root, ["a", "b", "x.png"]), b"ok")
        private = Path(os.path.realpath(self.tmp.name)) / "private"
        private.mkdir()
        (private / "x.png").write_bytes(b"secret")
        shutil.rmtree(root / "a" / "b")
        (root / "a" / "b").symlink_to(private)
        with self.assertRaises(OSError):
            kits._read_image(root, ["a", "b", "x.png"])

    def test_a_hard_linked_image_is_refused(self):
        root = Path(os.path.realpath(self.tmp.name)) / "src2"
        root.mkdir()
        (root / "x.png").write_bytes(b"one")
        os.link(root / "x.png", root / "y.png")
        self.assertIsNone(kits._read_image(root, ["x.png"]))

    def test_the_policy_never_goes_back(self):
        self.assertGreaterEqual(grants.POLICY, 5)


class RefusedWakes(HostCase):
    def test_refused_and_failed_wakes_give_back_their_rate_slot(self):
        self.studio.update("agt_main", stopped=True)
        self.studio.waker = lambda agent_id, by_robin=False: (False, "is resting")
        for i in range(30):
            with self.assertRaises(studio_mod.ToolError):
                self.studio._reach_seat(self.studio.agent("agt_main"), cause="evt_refused" + str(i) + "x", hop=0)
        self.assertEqual(self.store.tables.get("agent_turns", {}).get("agt_main", []), [])

        def broken(agent_id, by_robin=False):
            raise RuntimeError("waker crashed")
        self.studio.waker = broken
        with self.assertRaises(RuntimeError):
            self.studio._reach_seat(self.studio.agent("agt_main"), cause="evt_crashedxx", hop=0)
        self.assertFalse(self.studio.deliverer.receipts.open_turns("agt_main"), "no reservation left open")

    def test_a_link_above_the_store_is_refused_too(self):
        root = Path(os.path.realpath(self.tmp.name))
        (root / "real" / "brain" / "conv").mkdir(parents=True)
        (root / "real" / "brain" / "conv" / "x.png").write_bytes(b"ok")
        (root / "linked").symlink_to(root / "real")
        self.assertEqual(kits._read_image(root / "real" / "brain", ["conv", "x.png"]), b"ok")
        base = root / "real" / "brain"
        shutil.move(str(root / "real"), str(root / "moved"))
        (root / "real").symlink_to(root / "moved")
        fd_parts = Path(os.path.realpath(str(base))).parts
        self.assertIn("moved", fd_parts)
        self.assertEqual(kits._read_image(root / "moved" / "brain", ["conv", "x.png"]), b"ok")
        with self.assertRaises(OSError):
            kits._open_dir("/", list((root / "real").parts[1:]))


# -- closing during a start ------------------------------------------------------------------------

class CloseStopsStartingSeats(HostCase):
    def test_close_ends_a_first_turn_still_running(self):
        self.studio.register("agt_gem0002", name="Gem", role="worker", world="portfolio", provider="gemini",
                             session=None, parent="agt_main")
        proc = subprocess.Popen(["/bin/sleep", "60"], start_new_session=True)
        gem = providers.AgyCLI(run=lambda *a, **k: Done(0, ""), binary="/bin/agy")
        gem._live["start:/w"] = proc
        self.host.adapters["gemini"] = gem
        stopped, failed = self.host.stop_all_sessions()
        self.assertIn("Gem (while starting)", stopped)
        self.assertEqual(failed, [])
        self.assertIsNotNone(proc.poll(), "the turn's process is gone")
        seat = self.studio.agent("agt_gem0002")
        self.assertTrue(seat["stopped"])
        self.assertEqual(seat["rest"], "robin")


# -- late images -----------------------------------------------------------------------------------

class LateImages(HostCase):
    def test_images_found_after_a_turn_are_copied_and_named_to_the_seat(self):
        kit = Kits("test_codex_images_are_copied_with_their_prompt_once")
        kit.studio, kit.vault, kit.tmp, kit.store = self.studio, self.vault, self.tmp, self.store
        kit.seat("codex", "thr-1")
        entry = self.host.collect_late_images("agt_maker01")
        self.assertIn("take-01.png", entry["text"])
        self.assertEqual(sorted(entry["to"]), ["agt_maker01", "agt_pmlead1"])
        self.assertIsNone(self.host.collect_late_images("agt_maker01"), "nothing new: no line")

    def test_take_numbers_follow_the_order_images_were_made(self):
        root = Path(os.path.realpath(self.tmp.name)) / "order"
        folder = root / "generated_images" / "thr-9"
        folder.mkdir(parents=True)
        for name, when in (("exec-zzz.png", 100), ("exec-aaa.png", 200)):
            (folder / name).write_bytes(b"x")
            os.utime(folder / name, (when, when))
        day = root / "sessions" / "2026" / "10" / "28"
        day.mkdir(parents=True)
        (day / "rollout-x-thr-9.jsonl").write_text("\n".join(json.dumps({"item": {"kind": "image_gen.generation", "id": i,
                                                                                   "revisedPrompt": "p"}})
                                                             for i in ("exec-aaa", "exec-zzz")) + "\n")
        self.assertEqual([p.name for p, _ in kits.codex_images("thr-9", root=root)], ["exec-zzz.png", "exec-aaa.png"])


# -- Hermes while it is switched off ---------------------------------------------------------------

class HermesBlocked(HostCase):
    def test_hermes_never_runs_while_it_is_switched_off(self):
        hermes = providers.HermesCLI(run=lambda *a, **k: Done(0, ""), binary="/bin/hermes",
                                         toolless_verified=False)
        self.assertIn("outside", hermes.blocked)
        for call in (lambda: hermes.start(providers.LaunchSpec(name="w", cwd="/w", prompt="p")),
                     lambda: hermes.deliver("s", "n", cwd="/w", flags=[])):
            with self.assertRaises(providers.ProviderError):
                call()
        self.host.adapters["hermes"] = hermes
        status = self.host.check_roster()
        self.assertTrue(status["hermes"]["blocked"])
        self.assertFalse(any("Hermes" in t and "not ready" in t.lower() for t in self.activity()),
                         "a paused brand is not named as not ready")
        item = {b["provider"]: b for b in self.host.roster()["brands"]}["hermes"]
        self.assertFalse(item["ready"])
        self.assertIn("switched off", item["paused"])
        with self.assertRaises(studio_mod.ToolError):
            self.propose_pm(provider="hermes")


# -- the step hook ---------------------------------------------------------------------------------

class StepHook(unittest.TestCase):
    def run_hook(self, hook_input, reply=None, fail=False):
        with tempfile.TemporaryDirectory() as tmp:
            access = Path(tmp) / "access.json"
            access.write_text(json.dumps({"url": "http://127.0.0.1:1", "token": "tak_x"}))
            sent = []

            class Answer:
                def read(self):
                    return json.dumps({"result": reply or {}}).encode()

            def open_url(request, timeout):
                if fail:
                    raise OSError("host down")
                sent.append(json.loads(request.data))
                return Answer()
            out = io.StringIO()
            real = takama_step.sys.stdout
            takama_step.sys.stdout = out
            try:
                takama_step.main(["takama_step.py", str(access)], io.StringIO(json.dumps(hook_input)), open_url)
            finally:
                takama_step.sys.stdout = real
            return json.loads(out.getvalue()), sent

    def test_new_messages_come_back_as_context(self):
        reply = {"messages": [{"id": "evt_1", "thread": "evt_t", "from_name": "Robin", "text": "Make it gold."}], "more": 0}
        out, sent = self.run_hook({"tool_name": "Read", "tool_input": {"file_path": "Projects/A/a.md"}}, reply)
        self.assertEqual(sent[0]["doing"], "Read · Projects/A/a.md")
        context = out["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "PostToolUse")
        self.assertIn("Robin: Make it gold.", context)
        self.assertIn("evt_1", context)

    def test_file_contents_never_leave_the_hook(self):
        _, sent = self.run_hook({"tool_name": "Write", "tool_input": {"file_path": "a.md", "content": "SECRET draft"}})
        self.assertNotIn("SECRET", json.dumps(sent))

    def test_no_messages_or_no_host_adds_nothing(self):
        out, _ = self.run_hook({"tool_name": "Read"}, {"messages": []})
        self.assertEqual(out, {})
        out, _ = self.run_hook({"tool_name": "Read"}, fail=True)
        self.assertEqual(out, {})


class ClaudeSeatHooks(unittest.TestCase):
    def test_a_claude_seat_runs_the_step_hook_after_every_step(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "vault").mkdir()
            saved = launch.CLAUDE_WORK_ROOT
            launch.CLAUDE_WORK_ROOT = root / "work"
            try:
                flags, _ = launch.build("claude", agent_id="agt_c", state_root=root / "state", vault=root / "vault",
                                        host_url="http://127.0.0.1:1", token="tak_x", scope=None)
            finally:
                launch.CLAUDE_WORK_ROOT = saved
            settings = json.loads(flags[flags.index("--settings") + 1])
            hooks = settings["hooks"]["PostToolUse"][0]["hooks"]
            self.assertTrue(any("takama_step.py" in h["command"] for h in hooks))


# -- image stores ----------------------------------------------------------------------------------

def fake_stores(root):
    """Codex and Gemini image stores. A second Gemini conversation names the same image, with a prompt of its own."""
    codex = root / "codex"
    (codex / "generated_images" / "thr-1").mkdir(parents=True)
    (codex / "generated_images" / "thr-1" / "exec-abc.png").write_bytes(b"\x89PNG fake")
    day = codex / "sessions" / "2026" / "10" / "28"
    day.mkdir(parents=True)
    (day / "rollout-2026-10-28T01-00-00-thr-1.jsonl").write_text(json.dumps(
        {"type": "event_msg", "payload": {"item": {"type": "Extension", "kind": "image_gen.generation",
                                                    "id": "exec-abc", "revisedPrompt": "a tennis serve at dusk"}}}) + "\n")
    gemini = root / "gemini"
    (gemini / "conv-1" / ".system_generated" / "subagents").mkdir(parents=True)
    image = gemini / "conv-1" / "serve_dusk_1793.jpg"
    image.write_bytes(b"\xff\xd8 fake")
    (gemini / "conv-1" / ".system_generated" / "subagents" / "sub-9001.json").write_text("{}")
    logs = gemini / "sub-9001" / ".system_generated" / "logs"
    logs.mkdir(parents=True)
    (logs / "transcript.jsonl").write_text("\n".join(json.dumps(step) for step in (
        {"tool_calls": [{"name": "generate_image", "args": {"ImageName": '"serve_dusk"', "AspectRatio": '"1:1"',
                                                            "Prompt": '"Expanded: a serve at dusk, low angle"'}}]},
        {"content": "Generated image is saved at " + str(image) + "."})) + "\n")
    (gemini / "conv-2" / ".system_generated" / "subagents").mkdir(parents=True)
    (gemini / "conv-2" / "serve_dusk_1794.jpg").write_bytes(b"\xff\xd8 other")
    return {"codex": codex, "gemini": gemini}


class Kits(HostCase):
    def seat(self, provider, session):
        self.studio.register("agt_pmlead1", name="Portfolio PM", role="pm", world="portfolio", provider="codex",
                             session="p", parent="agt_main")
        self.studio.register("agt_maker01", name="Maker One", role="worker", world="portfolio", provider=provider,
                             session=session, parent="agt_pmlead1")
        self.studio.update("agt_maker01", grant=["Projects/Portfolio/Exploration/maker-one"])
        (self.vault / "Projects/Portfolio/Exploration/maker-one").mkdir(parents=True, exist_ok=True)
        self.studio.kit_roots = fake_stores(Path(os.path.realpath(self.tmp.name)))
        return self.studio.agent("agt_maker01")

    def test_codex_images_are_copied_with_their_prompt_once(self):
        agent = self.seat("codex", "thr-1")
        copied = self.studio.collect_images(agent)
        self.assertEqual(copied, ["Projects/Portfolio/Exploration/maker-one/take-01.png",
                                  "Projects/Portfolio/Exploration/maker-one/take-01.md"])
        note = (self.vault / copied[1]).read_text()
        self.assertIn("a tennis serve at dusk", note)
        self.assertEqual(self.studio.collect_images(agent), [], "never copied twice")

    def test_gemini_images_get_the_subagents_prompt(self):
        agent = self.seat("gemini", "conv-1")
        copied = self.studio.collect_images(agent)
        self.assertTrue(copied[0].endswith("take-01.jpg"))
        note = (self.vault / copied[1]).read_text()
        self.assertIn("Expanded: a serve at dusk", note)
        self.assertIn("1:1", note)

    def test_a_report_carries_the_collected_images(self):
        self.seat("codex", "thr-1")
        entry = self.studio.report("agt_maker01", "Here is my take.")
        self.assertIn("take-01.png", self.studio.book.texts(entry["thread"])[entry["id"]])
        receipts = self.store.tables["thread_entries"][entry["id"]]["receipts"]
        self.assertTrue(all(r["exists"] for r in receipts))

    def test_nothing_is_copied_through_a_link(self):
        agent = self.seat("codex", "thr-1")
        folder = self.vault / "Projects" / "Portfolio" / "Exploration" / "maker-one"
        folder.rmdir()
        elsewhere = Path(self.tmp.name) / "elsewhere"
        elsewhere.mkdir()
        folder.symlink_to(elsewhere)
        self.assertEqual(self.studio.collect_images(agent), [])
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_only_generated_images_from_the_seats_own_records(self):
        stores = fake_stores(Path(os.path.realpath(self.tmp.name)) / "x")
        (stores["codex"] / "generated_images" / "thr-1" / "private.png").write_bytes(b"not generated")
        self.assertEqual([p.name for p, _ in kits.codex_images("thr-1", root=stores["codex"])], ["exec-abc.png"])
        self.assertEqual(kits.gemini_images("conv-2", root=stores["gemini"]), [], "no record of its own: nothing")
        linked = stores["codex"] / "generated_images" / "thr-2"
        linked.symlink_to(stores["codex"] / "generated_images" / "thr-1")
        self.assertEqual(kits.codex_images("thr-2", root=stores["codex"]), [], "a linked folder is never read")

    def test_a_seat_whose_first_grant_is_a_file_gets_nothing_copied(self):
        self.seat("codex", "thr-1")
        self.studio.update("agt_maker01", grant=["Projects/Portfolio/result.md"])
        (self.vault / "Projects/Portfolio/result.md").write_text("x")
        self.assertEqual(self.studio.collect_images(self.studio.agent("agt_maker01")), [])
        self.assertFalse(any(p.name.startswith("take-") for p in (self.vault / "Projects/Portfolio").iterdir()))


# -- Gemini seats ----------------------------------------------------------------------------------

class GeminiSeats(HostCase):
    def test_a_gemini_seat_is_only_ever_a_worker(self):
        with self.assertRaises(studio_mod.ToolError):
            self.propose_pm(provider="gemini")

    def test_its_reply_is_posted_for_it_as_its_report(self):
        self.studio.register("agt_pmlead1", name="Portfolio PM", role="pm", world="portfolio", provider="codex",
                             session="p", parent="agt_main")
        self.studio.register("agt_gem0001", name="Gem", role="worker", world="portfolio", provider="gemini",
                             session="conv-1", parent="agt_pmlead1")
        gem = providers.AgyCLI(run=lambda *a, **k: Done(0, ""), binary="/bin/agy")
        gem.replies["conv-1"] = "Three stills are in my folder."
        self.host.adapters["gemini"] = gem
        entry = self.host.collect_reply("agt_gem0001")
        self.assertEqual(entry["kind"], "report")
        self.assertEqual(entry["to"], ["agt_pmlead1"])
        self.assertIsNone(self.host.collect_reply("agt_gem0001"), "posted once")


class AgyAdapter(unittest.TestCase):
    EVENTS = "\n".join(json.dumps(e) for e in (
        {"event": "init", "conversation_id": "conv-7", "init": {"cwd": "/w"}},
        {"event": "step_update", "step_update": {"step_type": "agent_response", "text_delta": "hi"}},
        {"event": "result", "result": {"conversation_id": "conv-7", "status": "SUCCESS", "response": "Done: take-01.jpg"}}))

    def test_a_turn_runs_in_the_sandbox_and_keeps_the_reply(self):
        calls = []

        def run(argv, **kwargs):
            calls.append(argv)
            return Done(0, self.EVENTS)
        agy = providers.AgyCLI(run=run, binary="/bin/agy")
        flags = ["--takama-sandbox", "/s/agy.sb", "--takama-tmp", "/s/tmp", "--add-dir", "/v/P"]
        session = agy.start(providers.LaunchSpec(name="g", cwd="/w", prompt="go", model="gemini-3.8-flash-low", flags=flags))
        self.assertEqual(session, "conv-7")
        argv = calls[0]
        self.assertEqual(argv[:6], ["/usr/bin/env", "TMPDIR=/s/tmp", "/usr/bin/sandbox-exec", "-f", "/s/agy.sb", "/bin/agy"])
        for part in ("-p", "go", "stream-json", "accept-edits", "--model", "gemini-3.8-flash-low", "--add-dir", "/v/P"):
            self.assertIn(part, argv)
        self.assertEqual(agy.take_reply("conv-7"), "Done: take-01.jpg")
        agy.deliver("conv-7", "ignored notice", cwd="/w", flags=flags)
        self.assertIn("--conversation", calls[1])
        self.assertIn(providers.AgyCLI.NOTICE, calls[1])

    def test_no_sandbox_no_turn_and_a_failed_turn_says_so(self):
        agy = providers.AgyCLI(run=lambda *a, **k: Done(0, self.EVENTS), binary="/bin/agy")
        with self.assertRaises(providers.ProviderError):
            agy.start(providers.LaunchSpec(name="g", cwd="/w", prompt="go"))
        failed = self.EVENTS.replace('"SUCCESS"', '"ERROR"')
        agy = providers.AgyCLI(run=lambda *a, **k: Done(0, failed), binary="/bin/agy")
        with self.assertRaises(providers.ProviderError):
            agy.start(providers.LaunchSpec(name="g", cwd="/w", prompt="go", flags=["--takama-sandbox", "s", "--takama-tmp", "t"]))


class AgyHooks(unittest.TestCase):
    def setUp(self):
        self.hooks = takama_agy_hooks
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(os.path.realpath(self.tmp.name))
        for name in ("work", "read", "write", "private"):
            (root / name).mkdir()
        (root / "work" / ".agents" / "plugins" / "takama").mkdir(parents=True)
        self.root = root
        self.config = {"url": "http://127.0.0.1:1", "token": "t", "read": [str(root / "read"), str(root / "work")],
                       "write": [str(root / "write")], "agents": str(root / "work" / ".agents")}

    def tearDown(self):
        self.tmp.cleanup()

    def decide(self, name, **args):
        return self.hooks.gate(self.config, {"toolCall": {"name": name, "args": args},
                                             "workspacePaths": [str(self.root / "work")]})["decision"]

    def test_the_gate(self):
        r = self.root
        self.assertEqual(self.decide("read_file", Path=str(r / "read" / "a.md")), "allow")
        self.assertEqual(self.decide("read_file", Path=str(r / "private" / "a.md")), "deny")
        self.assertEqual(self.decide("write_file", Path=str(r / "read" / "a.md"), Content="x"), "deny")
        self.assertEqual(self.decide("write_file", Path=str(r / "write" / "a.md"), Content="x"), "allow")
        self.assertEqual(self.decide("read_file", Path="notes.md"), "allow", "relative to the workspace")
        self.assertEqual(self.decide("write_file", Path="notes.md", Content="x"), "deny", "the work folder is not writable")
        self.assertEqual(self.decide("write_file", Path="../private/x.md"), "deny")
        self.assertEqual(self.decide("write_file", Path=str(r / "work" / ".agents" / "plugins" / "evil" / "hooks.json")), "deny")
        for name in ("run_command", "browser_click_element", "open_browser_url", "execute_browser_javascript",
                     "call_mcp_tool", "read_url_content", "search_web", "define_subagent", "something_new"):
            self.assertEqual(self.decide(name, Url="https://example.com"), "deny", name)
        self.assertEqual(self.decide("generate_image", Prompt="a serve", ImageName="serve", AspectRatio="1:1"), "allow")
        self.assertEqual(self.decide("generate_image", Prompt="x", ImagePaths=[str(r / "private" / "p.png")]), "deny")
        self.assertEqual(self.decide("invoke_subagent", TypeName="image-generator", Prompt="one image"), "allow")
        self.assertEqual(self.decide("invoke_subagent", TypeName="browser", Prompt="go"), "deny")
        self.assertEqual(self.decide("read_file", Path=str(r / "read" / "a.md"), Extra="/etc/passwd"), "deny", "unknown text argument")
        self.assertEqual(self.decide("read_file", Path=str(r / "read" / "a.md"), StartLine=3), "allow", "plain numbers are fine")
        self.assertEqual(self.decide("read_file", Path="file://localhost" + str(r / "read" / "a.md")), "allow")
        self.assertEqual(self.decide("read_file", Path="file://localhost" + str(r / "private" / "a.md")), "deny")
        self.assertEqual(self.decide("read_file", Path="file://evil.example" + str(r / "read" / "a.md")), "deny")
        self.assertEqual(self.decide("read_file", Path="file://" + str(r / "re%61d" / ".." / "private" / "a.md")), "deny",
                         "percent escapes decoded before resolving")
        self.assertEqual(self.decide("read_file", Path="~/secrets.txt"), "deny")
        (r / "read" / "link").symlink_to(r / "private")
        self.assertEqual(self.decide("read_file", Path=str(r / "read" / "link" / "a.md")), "deny", "links resolved")

    def test_the_inbox_injects_messages_and_the_gate_takes_none(self):
        sent = []

        def post(config, body, timeout):
            sent.append(body)
            return {"messages": [{"id": "evt_1", "thread": "evt_t", "from_name": "Robin", "text": "Warmer light."}], "more": 0}
        cfg = self.root / "cfg.json"
        cfg.write_text(json.dumps(self.config))
        out = io.StringIO()
        real = self.hooks.sys.stdout
        self.hooks.sys.stdout = out
        try:
            self.hooks.main(["h", "inbox", str(cfg)], io.StringIO("{}"), post)
            self.hooks.main(["h", "gate", str(cfg)], io.StringIO(json.dumps({"toolCall": {"name": "read_file",
                            "args": {"Path": str(self.root / "read" / "a.md")}}})), post)
        finally:
            self.hooks.sys.stdout = real
        first, second = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertIn("Robin: Warmer light.", first["injectSteps"][0]["userMessage"])
        self.assertIn("final reply", first["injectSteps"][0]["userMessage"])
        self.assertEqual(second, {"decision": "allow"})
        self.assertIs(sent[1]["take"], False)


class GeminiBuild(unittest.TestCase):
    def test_a_gemini_seat_gets_its_plugin_hooks_and_sandbox(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(os.path.realpath(tmp))
            (root / "vault" / "Projects" / "P").mkdir(parents=True)
            sight = read_scope.for_agent(root / "vault", "worker", root / "vault" / "Projects" / "P")
            flags, cwd = launch.build("gemini", agent_id="agt_gem0001", state_root=root / "state", vault=root / "vault",
                                      host_url="http://127.0.0.1:1", token="tak_x", scope=None, sight=sight)
            plugin = Path(cwd) / ".agents" / "plugins" / "takama"
            hooks = json.loads((plugin / "hooks.json").read_text())
            self.assertIn("gate", hooks["takama-gate"]["PreToolUse"][0]["hooks"][0]["command"])
            self.assertIn("inbox", hooks["takama-inbox"]["PreInvocation"][0]["command"])
            profile = Path(flags[flags.index("--takama-sandbox") + 1]).read_text()
            allow_writes = [line for line in profile.splitlines() if line.startswith("(allow file-write* (subpath")][0]
            self.assertNotIn('"' + os.path.realpath(cwd) + '"', allow_writes, "the work folder is not writable")
            self.assertIn('(deny process-exec (literal "/usr/bin/open"))', profile)
            self.assertIn('(deny file-read-data file-read-xattr (subpath "' + str(Path.home()) + '"))', profile)
            (plugin.parent / "evil").mkdir()
            launch.build("gemini", agent_id="agt_gem0001", state_root=root / "state", vault=root / "vault",
                         host_url="http://127.0.0.1:1", token="tak_x", scope=None, sight=sight)
            self.assertFalse((plugin.parent / "evil").exists(), "the .agents folder is rebuilt from nothing")
            self.assertIn(str(root / "vault" / "Projects" / "P"), flags)


# -- each brand's sign-in --------------------------------------------------------------------------

class Done:
    def __init__(self, code, out, err=""):
        self.code, self.out, self.err = code, out, err


def adapter(cls, code, out):
    calls = []

    def run(argv, **kwargs):
        calls.append(argv)
        return Done(code, out)
    item = cls(run=run, binary="/bin/" + cls.name)
    return item, calls


class AdapterChecks(unittest.TestCase):
    def test_claude_reads_auth_status(self):
        item, calls = adapter(providers.ClaudeCLI, 0, '{"loggedIn": false}')
        self.assertFalse(item.readiness()["signed_in"])
        self.assertEqual(calls[0][1:], ["auth", "status"])
        item, _ = adapter(providers.ClaudeCLI, 0, '{"loggedIn": true}')
        self.assertTrue(item.readiness()["signed_in"])

    def test_codex_reads_login_status(self):
        item, calls = adapter(providers.CodexCLI, 0, "Logged in using ChatGPT\n")
        self.assertTrue(item.readiness()["signed_in"])
        self.assertEqual(calls[0][1:], ["login", "status"])
        item, _ = adapter(providers.CodexCLI, 1, "Not logged in\n")
        self.assertFalse(item.readiness()["signed_in"])

    def test_hermes_reads_its_provider_line(self):
        item, _ = adapter(providers.HermesCLI, 0, "  Model:  deepseek-flash\n  Provider:     DeepSeek\n")
        self.assertEqual(item.readiness(), {"signed_in": True, "detail": None, "service": "DeepSeek"})
        item, _ = adapter(providers.HermesCLI, 0, "  Provider:     none\n")
        self.assertFalse(item.readiness()["signed_in"])
        self.assertNotIn("service", item.readiness())
        item, _ = adapter(providers.HermesCLI, 0, "something else\n")
        self.assertIsNone(item.readiness()["signed_in"])


if __name__ == "__main__":
    unittest.main()
