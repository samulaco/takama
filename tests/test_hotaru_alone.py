"""Hotaru on the brand that reads only his own folder: the choice, his money, his launch, his tools and what TAKAMA tells him."""
from pathlib import Path
import json
import tempfile
import threading
import time
import unittest
from unittest import mock

import takama_mcp
from agents import hermes_box
from agents import resident_home
from core import studio_base
from host_case import HostCase, RecordingProvider
from studio import launch
from tables import spatial

NAME, HIM = hermes_box.NAME, resident_home.AGENT
SECRET = "Projects/Koma/Koma.md"


class AloneCase(HostCase):
    projects = ("Koma",)
    real_path = True

    def make_vault(self):
        super().make_vault()
        for path, text in {SECRET: "The film nobody may read.", "AGENTS.md": "Rules of the house.", "SECURITY.md": "More rules.",
                           "Areas/Design System/ds.md": "The owner's design notes.", "Projects/Hotaru/a.md": "# Mine",
                           "Projects/Hotaru/TAKAMA/threads/old.md": "closed"}.items():
            (self.vault / path).parent.mkdir(parents=True, exist_ok=True)
            (self.vault / path).write_text(text)

    def make_adapters(self):
        self.hermes, self.claude = RecordingProvider("ses_1"), RecordingProvider("claude-1")
        self.hermes.synchronous = True
        return {**super().make_adapters(), "claude": self.claude, NAME: self.hermes}

    def setUp(self):
        super().setUp()
        self.him, self.box = self.host.resident, hermes_box.of(self.host.state_root)

    def owner(self, **body):
        return self.him.owner({"resident": "hotaru", **body})

    def wake(self):
        self.owner(provider=NAME, model=None)
        self.owner(awake=True)
        self.settle(lambda: not any(t.name == "takama-resident" for t in threading.enumerate()))
        return self.studio.agent(HIM)

    def spend(self, dollars):
        self.box.folders()
        self.box.spent.write_text(json.dumps({"days": {time.strftime("%Y-%m-%d", time.localtime(self.him.clock())): dollars}}))


class Choice(AloneCase):
    def test_he_never_moves_to_it_unless_the_owner_chooses(self):
        self.assertIn(NAME, self.him.brands())
        with mock.patch.object(self.him, "brands", return_value=[NAME, "claude"]):
            self.assertEqual(self.him.seat()["provider"], "claude")
        view = self.owner(provider=NAME, model=None)
        self.assertEqual((view["provider"], view["cost"], view["money"]), (NAME, "pay-per-use", {"spent": 0, "limit": hermes_box.DAILY}))
        with self.assertRaises(studio_base.ToolError):
            self.owner(provider=NAME, model="deepseek-pro")

    def test_nobody_else_gets_it(self):
        with self.assertRaises(studio_base.ToolError):
            self.host.call_tool("agt_main", "propose_agent", {"role": "pm", "name": "Koma PM", "world": "koma", "provider": NAME, "task": "x"})
        self.assertNotIn(NAME, [b["provider"] for b in self.host.call_tool("agt_main", "roster", {})["brands"]])
        shown = {b["provider"]: b for b in self.host.roster()["brands"]}
        self.assertEqual(shown[NAME]["money"]["limit"], hermes_box.DAILY)
        self.assertNotIn("money", shown["claude"])
        self.assertNotIn(NAME, json.dumps(takama_mcp.TOOLS), "no tool offers it to an agent")


class Money(AloneCase):
    def test_his_energy_is_what_is_left_of_the_day(self):
        self.owner(provider=NAME, model=None)
        self.assertEqual(self.owner(daily=2)["money"], {"spent": 0, "limit": 2})
        self.spend(.5)
        self.assertEqual(self.him.energy(), {"left": 75, "known": True, "until": None})
        self.spend(2)
        spent = self.him.energy()
        self.assertEqual(spent["left"], 0)
        self.assertGreater(spent["until"], time.time())
        with self.assertRaises(studio_base.ToolError):
            self.owner(awake=True)
        self.assertEqual(self.hermes.specs, [])
        for bad in (0, 1000, "2", None):
            with self.assertRaises(studio_base.ToolError):
                self.owner(daily=bad)


class Launch(AloneCase):
    def test_he_starts_in_his_box_knowing_only_his_folder(self):
        him = self.wake()
        self.assertEqual((him["provider"], him["session"], him.get("failed")), (NAME, "ses_1", None))
        spec = self.hermes.specs[0]
        self.assertEqual(spec.flags, ["--takama-box", str(self.box.root)])
        self.assertIn("Projects/Hotaru", spec.prompt)
        self.assertIn(self.host.studio.direct_room(resident_home.AGENT), spec.prompt)
        for word in (str(self.vault), "Projects/Koma", "Koma", "Areas/", "AGENTS.md", "SECURITY.md", "Design System", "commons"):
            self.assertNotIn(word, spec.prompt)
        self.assertFalse((Path(spec.cwd) / "AGENTS.md").exists(), "his program would read it by itself")
        settings = json.loads(self.box.settings.read_text())
        access = json.loads(Path(settings["mcp_servers"]["takama"]["args"][-1]).read_text())
        self.assertEqual((access["role"], access["files"]), ("alone", {"root": str(self.vault / "Projects/Hotaru"), "name": "Projects/Hotaru"}))
        profile = self.box.profile.read_text()
        self.assertNotIn("Koma", profile)
        self.assertIn('"' + str(self.vault / "Projects/Hotaru/TAKAMA/threads") + '"', profile.splitlines()[-1])

    def test_a_new_security_policy_rebuilds_his_box(self):
        self.wake()
        self.box.profile.write_text("")
        self.studio.update(HIM, policy=1)
        launch.refresh_all(self.studio, vault=self.vault, state_root=self.host.state_root, host_url=self.host.url, find=lambda _: [])
        self.assertIsNone(self.studio.agent(HIM).get("failed"))
        self.assertIn("(deny network-outbound)", self.box.profile.read_text())
        self.assertEqual(self.studio.agent(HIM)["flags"], ["--takama-box", str(self.box.root)])


class Told(AloneCase):
    def setUp(self):
        super().setUp()
        self.wake()

    def refused(self, name, **args):
        with self.assertRaises(studio_base.ToolError) as caught:
            self.host.call_tool(HIM, name, args)
        return str(caught.exception)

    def test_his_tools_open_nothing_of_another_project(self):
        self.refused("preview_media", paths=["Projects/Koma/a.png"])
        self.refused("collect", path=SECRET)
        self.refused("commons", action="read")
        shown = json.dumps([self.host.call_tool(HIM, "practice", {"action": "browse"}), self.host.call_tool(HIM, "read_space", {})])
        self.assertNotIn("Koma", shown)

    def test_he_screenshots_his_own_pages_and_they_reach_nothing_else(self):
        self.assertIn("your own folder", self.refused("screenshot", url="http://127.0.0.1:9/"))
        (self.vault / "Projects/Hotaru/moon.html").write_text("<p>moon")
        seen = {}
        def shoot(url, size, wait, full, out, only=None):
            seen.update(url=url, only=only)
            raise studio_base.ToolError("no picture today")
        with self.assertRaises(studio_base.ToolError):
            spatial.screenshot(self.studio, self.host.viewer, HIM, {"path": "Projects/Hotaru/moon.html"}, shoot=shoot)
        self.assertIn(":" + str(seen["only"]) + "/", seen["url"])

    def test_takamas_own_words_leave_out_the_owners_other_files(self):
        clean = lambda value: self.him.only_his(self.studio.agent(HIM), value)
        self.assertEqual(clean("You looked at\nProjects/Koma/a.png\nProjects/Hotaru/b.svg"), "You looked at\nProjects/Hotaru/b.svg")
        self.assertEqual(clean({"path": SECRET, "at": 5}), {"path": "(outside your folder)", "at": 5})
        self.assertEqual(clean([str(self.vault / SECRET)]), ["(outside your folder)"])
        robins = {"from": studio_base.ROBIN, "text": "Look at " + SECRET}
        self.assertEqual(clean([robins]), [robins], "what the owner wrote to him stays as written")
        self.studio.update(HIM, provider="claude")
        self.assertEqual(clean(SECRET), SECRET, "on another brand nothing changes")


class Tools(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        access = {"role": "alone", "url": "http://127.0.0.1:1", "token": "t", "files": {"root": str(self.folder), "name": "Projects/Hotaru"}}
        for patch in (mock.patch.dict(takama_mcp.ACCESS, access, clear=True), mock.patch.object(takama_mcp, "after_step", self.step)):
            patch.start()
            self.addCleanup(patch.stop)
        self.steps, self.news = [], None

    def step(self, name, args, file):
        self.steps.append((name, file))
        return self.news

    def ask(self, name, reply=None, **args):
        message = {"id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}
        return takama_mcp.handle(message, call=lambda *_: reply)["result"]

    def test_he_gets_his_tools_and_file_tools_at_once(self):
        tools = [t["name"] for t in takama_mcp.handle({"id": 1, "method": "tools/list"})["result"]["tools"]]
        self.assertTrue({"read_file", "write_file", "screenshot", "research", "thoughts", "post", "read"} <= set(tools))
        self.assertFalse({"commons", "propose_agent", "roster", "assign"} & set(tools))

    def test_his_files_are_opened_in_his_box_and_the_step_is_told(self):
        (self.folder / "a.md").write_text("mine")
        self.news = "Robin wrote: hello"
        result = self.ask("read_file", path="a.md")
        self.assertEqual([c["text"] for c in result["content"]], ["1\tmine", "Robin wrote: hello"])
        self.assertEqual(self.steps, [("read_file", str(self.folder / "a.md"))])

    def test_a_refusal_is_an_ordinary_answer(self):
        self.assertEqual(self.ask("collect", {"error": "Choose a visible file"}),
                         {"content": [{"type": "text", "text": "Not done. Choose a visible file"}], "isError": False})
        with mock.patch.dict(takama_mcp.ACCESS, {"role": "pm"}):
            self.assertTrue(self.ask("collect", {"error": "Choose a visible file"})["isError"])


if __name__ == "__main__":
    unittest.main()
