"""Brands checked before a start, seats named after their project, and what the page learns about both."""
import glob
import unittest
from pathlib import Path

from agents import providers as providers_mod
from server import owner_api
from studio import studio as studio_mod
from host_case import HostCase, only_own_tests
import test_seats


class Done:
    def __init__(self, code, out):
        self.returncode, self.stdout, self.stderr = code, out, ""


class Fixture(HostCase):
    def block_hermes(self):
        self.host.adapters["hermes"] = providers_mod.HermesCLI(run=lambda *a, **k: Done(0, ""), binary="/bin/hermes",
                                                               toolless_verified=False)
        self.host.check_roster()


# -- brands checked again --------------------------------------------------------------------------

class BrandsCheckedAgain(Fixture):
    def test_a_sign_in_since_the_start_counts(self):
        self.codex.readiness = lambda: {"signed_in": False, "detail": "Codex is signed out"}
        self.host.check_roster()
        self.codex.readiness = lambda: {"signed_in": True, "detail": None}
        self.assertEqual(self.propose_pm()["status"], "launching")
        self.assertTrue(self.host.roster_status["codex"]["signed_in"])

    def test_still_signed_out_says_where_to_sign_in(self):
        self.codex.readiness = lambda: {"signed_in": False, "detail": "Codex is signed out"}
        self.host.check_roster()
        with self.assertRaises(studio_mod.ToolError) as ctx:
            self.propose_pm()
        self.assertIn("Sign in from Brands", str(ctx.exception))

    def test_an_unchecked_brand_is_checked_not_assumed_ready(self):
        self.codex.readiness = lambda: {"signed_in": False, "detail": "Codex is signed out"}
        self.host.roster_status = {}
        with self.assertRaises(studio_mod.ToolError):
            self.propose_pm()

    def test_a_sign_out_after_an_old_check_counts(self):
        self.codex.readiness = lambda: {"signed_in": True, "detail": None}
        self.host.check_roster()
        self.host.roster_status["codex"]["checked"] = "2026-01-01T00:00:00+00:00"
        self.codex.readiness = lambda: {"signed_in": False, "detail": "Codex is signed out"}
        with self.assertRaises(studio_mod.ToolError):
            self.propose_pm()

    def test_recheck_brand_updates_only_that_brand(self):
        self.codex.readiness = lambda: {"signed_in": True, "detail": None}
        before = dict(self.host.check_roster())
        item = self.host.recheck_brand("codex")
        self.assertTrue(item["signed_in"])
        self.assertEqual(self.host.roster_status["claude"], before["claude"])


# -- brands that are off ---------------------------------------------------------------------------

class OffBrandsNeverReachTheCard(Fixture):
    def test_robin_cannot_ask_for_a_lead_on_a_brand_that_is_off(self):
        self.block_hermes()
        with self.assertRaises(studio_mod.ToolError) as ctx:
            self.host.robin_studio("lead", {"world": "portfolio", "provider": "hermes"})
        self.assertIn("outside", str(ctx.exception))
        self.assertEqual(self.store.tables.get("launches", {}), {})

    def test_a_new_project_with_a_lead_on_a_brand_that_is_off_is_refused_before_anything_is_made(self):
        self.block_hermes()
        with self.assertRaises(studio_mod.ToolError):
            self.host.robin_add_world({"name": "The far shore", "lead": {"provider": "hermes"}})
        self.assertFalse((self.vault / "Projects" / "The far shore").exists())

    def test_a_card_whose_brand_signed_out_is_not_started(self):
        self.codex.readiness = lambda: {"signed_in": True, "detail": None}
        self.host.check_roster()
        card = self.host.launches.propose_by_robin("portfolio", "codex", None, "Lead it.")
        self.codex.readiness = lambda: {"signed_in": False, "detail": "Codex is signed out"}
        self.host.recheck_brand("codex")
        with self.assertRaises(studio_mod.ToolError):
            self.host.robin_launch("launch_approve", {"request": card["request"], "revision": card["revision"]})
        self.assertEqual(self.host.launches.get(card["request"])["status"], "proposed")

    def test_a_card_cannot_be_changed_to_a_brand_that_is_off(self):
        self.block_hermes()
        card = self.host.launches.propose_by_robin("portfolio", "codex", None, "Lead it.")
        with self.assertRaises(studio_mod.ToolError):
            self.host.robin_launch("launch_change", {"request": card["request"], "revision": card["revision"],
                                                   "changes": {"provider": "hermes"}})


# -- names, reasons and folders --------------------------------------------------------------------

class SeatsNamedAfterTheirProject(Fixture):
    def test_a_lead_robin_asks_for_is_the_projects_pm(self):
        card = self.host.launches.propose_by_robin("portfolio", "codex", None, "Lead it.")
        self.assertEqual(self.host.launches.get(card["request"])["request"]["name"], "Portfolio PM")

    def test_a_given_name_is_kept(self):
        card = self.host.launches.propose_by_robin("portfolio", "codex", None, "Lead it.", name="Iris")
        self.assertEqual(self.host.launches.get(card["request"])["request"]["name"], "Iris")


class FailedSeatsSayWhy(unittest.TestCase):
    def test_the_reason_is_words_not_a_python_repr(self):
        agent = {"failed": "RuntimeError('Hermes is off in TAKAMA: its turns run outside the sandbox')"}
        self.assertEqual(owner_api.failure_text(agent), "Hermes is off in TAKAMA: its turns run outside the sandbox")
        self.assertEqual(owner_api.failure_text({"failed": "plain words"}), "plain words")
        self.assertIsNone(owner_api.failure_text({}))


class VaultFoldersForThePage(Fixture):
    def test_names_of_top_folders_only_and_never_hidden_ones(self):
        (self.vault / ".obsidian").mkdir()
        (self.vault / "Home.md").write_text("x")
        view = owner_api.vault_view(self.vault)
        self.assertEqual(view, {"name": "vault", "roots": ["Operations", "Projects"]})
        self.assertEqual(self.host.robin_state()["vault"], view)

    def test_no_vault_no_folders(self):
        self.assertIsNone(owner_api.vault_view(None))


# -- the Brands panel ------------------------------------------------------------------------------

class BrandsPanel(Fixture):
    """Check again, Sign in and Update."""

    def setUp(self):
        Fixture.setUp(self)
        self.opened = []
        self.host._open_terminal = lambda argv: self.opened.append(argv) or " ".join(argv)
        self.codex.binary = "/opt/bin/codex"
        self.codex.SIGNIN, self.codex.UPDATE = ["login"], ["update"]

    def test_check_again_reads_every_brand_now(self):
        self.codex.readiness = lambda: {"signed_in": False, "detail": "Codex is signed out"}
        self.host.check_roster()
        self.codex.readiness = lambda: {"signed_in": True, "detail": None}
        brands = {b["provider"]: b for b in self.host.robin_studio("brands_check", {})["brands"]}
        self.assertTrue(brands["codex"]["ready"])
        self.assertTrue(brands["codex"]["signin"])
        self.assertEqual(brands["codex"]["update"], "terminal")

    def test_a_brand_that_says_it_is_signed_out_gets_its_sign_in_opened_once(self):
        self.assertIsNone(self.studio.signed_out, "only the running host opens Terminal by itself")
        self.studio.signed_out = self.host.brand_signed_out
        self.studio.register("agt_a", name="maker a", role="worker", world="portfolio", provider="codex", session="a")
        self.studio.register("agt_b", name="maker b", role="worker", world="portfolio", provider="codex", session="b")
        self.studio.turn_ended("agt_a", ok=False, error="You've hit your usage limit. Try again in 30 minutes.")
        self.studio.turn_ended("agt_a", ok=False, error="Something else broke")
        self.assertEqual(self.opened, [], "only a sign-in error opens a sign-in")
        self.studio.turn_ended("agt_a", ok=False, error="Login expired · Please run /login")
        self.studio.turn_ended("agt_b", ok=False, error="OAuth token expired: please log in again")
        self.assertEqual(self.opened, [["/opt/bin/codex", "login"]], "once, however many agents meet it")
        self.assertTrue(any("signed out: TAKAMA opened its sign-in" in a["text"] for a in self.studio.store.tables.get("activity", {}).values()))
        self.studio.update("agt_b", failed=None)
        self.studio.turn_ended("agt_b")
        self.studio.turn_ended("agt_a", ok=False, error="Login expired · Please run /login")
        self.assertEqual(len(self.opened), 2, "it worked again in between, so this is a new sign-out")
        self.host._open_terminal = lambda argv: (_ for _ in ()).throw(OSError("no Terminal"))
        self.host.brand_signed_in("codex")
        self.studio.turn_ended("agt_b", ok=False, error="Login expired · Please run /login")

    def test_sign_in_opens_the_brands_own_command_in_terminal(self):
        result = self.host.robin_studio("brand_signin", {"provider": "codex"})
        self.assertEqual(result, {"opened": "sign-in", "provider": "codex"})
        self.assertEqual(self.opened, [["/opt/bin/codex", "login"]])
        self.assertTrue(any("Codex" in t and "sign-in" in t for t in
                            [a["text"] for a in self.store.tables.get("activity", {}).values()]))

    def test_a_brand_that_is_off_has_no_sign_in(self):
        self.block_hermes()
        with self.assertRaises(studio_mod.ToolError):
            self.host.robin_studio("brand_signin", {"provider": "hermes"})
        self.assertEqual(self.opened, [])

    def test_update_waits_while_a_seat_of_that_brand_works(self):
        self.studio.update("agt_main", busy=True)
        with self.assertRaises(studio_mod.Conflict):
            self.host.robin_studio("brand_update", {"provider": "codex"})
        self.studio.update("agt_main", busy=False)
        self.host.robin_studio("brand_update", {"provider": "codex"})
        self.assertEqual(self.opened, [["/opt/bin/codex", "update"]])

    def test_a_cli_inside_a_mac_app_is_updated_by_the_app(self):
        self.codex.binary = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"
        with self.assertRaises(studio_mod.ToolError) as ctx:
            self.host.robin_studio("brand_update", {"provider": "codex"})
        self.assertIn("update the app", str(ctx.exception))
        self.assertEqual(self.host.roster()["brands"][[b["provider"] for b in self.host.roster()["brands"]].index("codex")]["update"], "app")

    def test_the_real_brands_name_their_own_commands(self):
        self.assertEqual(providers_mod.ClaudeCLI.SIGNIN, ["auth", "login"])
        self.assertEqual(providers_mod.CodexCLI.SIGNIN, ["login"])
        self.assertEqual(providers_mod.AgyCLI.SIGNIN, [])
        self.assertIsNone(providers_mod.HermesCLI.SIGNIN)

    def test_version_is_the_first_line_of_the_clis_answer(self):
        class Run:
            def __call__(self, argv, **kw):
                return providers_mod.Completed(0, "2.1.319 (Claude Code)\nmore")
        cli = providers_mod.ClaudeCLI(run=Run(), binary="/bin/claude")
        self.assertEqual(cli.version(), "2.1.319 (Claude Code)")


# -- renaming seats --------------------------------------------------------------------------------

class RenamingSeats(Fixture):
    def test_robin_renames_a_seat_and_others_address_it_by_the_new_name(self):
        self.studio.register("agt_pm", name="lead", role="pm", world="portfolio", provider="codex", session="p")
        self.host.robin_studio("seat_rename", {"agent": "agt_pm", "name": "Portfolio PM"})
        self.assertEqual(self.studio.agent("agt_pm")["name"], "Portfolio PM")
        self.assertEqual(self.studio.mentions("@Portfolio PM, look", {"agt_pm": "Portfolio PM"}), ["agt_pm"])

    def test_names_stay_unique_and_readable(self):
        self.studio.register("agt_pm", name="Portfolio PM", role="pm", world="portfolio", provider="codex", session="p")
        self.studio.register("agt_w", name="maker", role="worker", world="portfolio", provider="codex", session="w")
        for bad in ("portfolio pm", "", "Robin", "Main", "@x", "x" * 41):
            with self.assertRaises((studio_mod.ToolError, studio_mod.Conflict), msg=bad):
                self.studio.rename("agt_w", bad)

    def test_a_renamed_main_still_answers_to_at_main(self):
        self.studio.rename("agt_main", "Omoikane")
        candidates = {"agt_main": "Omoikane"}
        self.assertEqual(self.studio.mentions("@Main can you look?", candidates), ["agt_main"])
        self.assertEqual(self.studio.mentions("@Omoikane hi", candidates), ["agt_main"])


# -- images already saved --------------------------------------------------------------------------

@only_own_tests
class NoTakeTwice(test_seats.Kits):
    """An image already in the seat's folder is never copied again as another take."""

    def test_an_image_the_seat_saved_itself_is_not_collected_again(self):
        agent = self.seat("codex", "thr-1")
        original = [p for p in glob.glob(str(self.studio.kit_roots["codex"]) + "/**/*.png", recursive=True)][0]
        folder = self.vault / "Projects/Portfolio/Exploration/maker-one"
        (folder / "boat.png").write_bytes(Path(original).read_bytes())
        self.assertEqual(self.studio.collect_images(agent), [])
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["boat.png"])


if __name__ == "__main__":
    unittest.main()
