"""``screenshot``: the URL and port checks, the Chrome argument list, the limiter, and the tool with a fake runner."""
import socket
import urllib.error
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from work import capture
from tables import spatial
from agents import resident_home
from studio import studio
import takama_mcp
from core import threads
from work import viewer
from core.coordination_store import CoordinationStore


class UrlTests(TestCase):
    def test_only_plain_loopback_pages_pass(self):
        for url in ("http://127.0.0.1:8000/", "http://localhost:3000/a?b=1", "https://localhost/", "http://[::1]:9000/x"):
            self.assertEqual(capture.check_url(url), url)
        for url in ("http://example.com/", "http://127.0.0.2:80/", "http://127.0.0.1.evil.com/", "http://localhost.evil.com/",
                    "file:///etc/passwd", "ftp://127.0.0.1/", "javascript:1", "http://user:pw@127.0.0.1:80/",
                    "http://127.0.0.1:99999/", "http://127.0.0.1/ x", "--screenshot=/tmp/x", "", None, 5,
                    "http://0.0.0.0:80/", "http://[::ffff:8.8.8.8]/"):
            with self.assertRaises(capture.CaptureError, msg=url):
                capture.check_url(url)

    def test_takamas_own_ports_are_refused(self):
        for port in (7387, 7388, 4302):
            with self.assertRaises(capture.CaptureError):
                capture.check_url("http://127.0.0.1:%d/" % port)
        with self.assertRaises(capture.CaptureError):
            capture.check_url("http://localhost:5555/", refused={5555})
        with mock.patch.object(capture, "OWN_PORTS", {6001}):
            with self.assertRaises(capture.CaptureError):
                capture.check_url("http://[::1]:6001/")

    def test_options(self):
        self.assertEqual(capture.check_options({}), ("desktop", 1500, False))
        self.assertEqual(capture.check_options({"size": "phone", "wait_ms": 0, "full_page": True}), ("phone", 0, True))
        for bad in ({"size": "tv"}, {"wait_ms": 8001}, {"wait_ms": -1}, {"wait_ms": 1.5}, {"wait_ms": True}, {"full_page": "yes"}):
            with self.assertRaises(capture.CaptureError):
                capture.check_options(bad)


class RunnerTests(TestCase):
    def test_argv_is_a_list_with_the_dead_proxy_and_a_fresh_profile(self):
        argv = capture.build_argv("/chrome", "/tmp/p", "/tmp/o.png", "http://127.0.0.1:9000/", "phone", 2000, False)
        self.assertIsInstance(argv, list)
        self.assertIn("--proxy-server=http://127.0.0.1:9", argv)
        for flag in ("--headless=new", "--user-data-dir=/tmp/p", "--window-size=390,844", "--virtual-time-budget=2000",
                     *capture.SMOOTH,
                     "--screenshot=/tmp/o.png", "--disable-extensions", "--mute-audio"):
            self.assertIn(flag, argv)
        self.assertEqual(argv[-1], "http://127.0.0.1:9000/")
        self.assertIn("--window-size=1440,4000", capture.build_argv("/c", "/p", "/o", "http://localhost/", "desktop", 0, True))

    def test_a_page_that_may_load_from_one_port_only_goes_through_it_even_on_this_mac(self):
        argv = capture.build_argv("/c", "/p", "/o", "http://127.0.0.1:5/a.html", "desktop", 0, False, only=5)
        self.assertIn("--proxy-server=http://127.0.0.1:5", argv)
        self.assertIn("--proxy-bypass-list=<-loopback>", argv)

    def test_the_folder_server_answers_for_no_other_address(self):
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "a.html").write_text("mine")
            with capture.VaultServer(lambda rel: rel == "a.html", lambda rel: Path(tmp) / rel) as server:
                def ask(line):
                    with socket.create_connection(("127.0.0.1", server.port), timeout=5) as link:
                        link.sendall(("GET " + line + " HTTP/1.0\r\n\r\n").encode())
                        return link.makefile("rb").read().decode()
                self.assertIn("mine", ask("http://127.0.0.1:%d/a.html" % server.port))
                for line in ("http://example.com/a.html", "http://127.0.0.1:%d/a.html" % (server.port + 1), "http://localhost:%d/a.html" % server.port, "/b.html"):
                    self.assertIn(" 404 ", ask(line), line)

    def test_shoot_uses_the_runner_cleans_the_profile_and_needs_a_picture(self):
        seen = {}

        def good(argv, timeout):
            seen["argv"], seen["timeout"] = argv, timeout
            profile = Path(next(a for a in argv if a.startswith("--user-data-dir=")).split("=", 1)[1])
            self.assertTrue(profile.is_dir())
            seen["profile"] = profile
            Path(next(a for a in argv if a.startswith("--screenshot=")).split("=", 1)[1]).write_bytes(b"png")
            return 0, ""

        with TemporaryDirectory() as temp:
            out = Path(temp) / "o.png"
            capture.shoot("http://localhost:8000/", "desktop", 100, False, out, runner=good, chrome="/chrome")
            self.assertEqual(out.read_bytes(), b"png")
            self.assertEqual(seen["timeout"], capture.SMOOTH_TIMEOUT)
            self.assertFalse(seen["profile"].exists())
            with self.assertRaises(capture.CaptureError):
                capture.shoot("http://localhost:8000/", "desktop", 100, False, Path(temp) / "none.png",
                              runner=lambda a, t: (1, "boom"), chrome="/chrome")

    def test_a_page_that_hangs_is_taken_again_the_plain_way(self):
        tries = []

        def hangs(argv, timeout):
            tries.append((set(capture.SMOOTH) <= set(argv), timeout))
            if tries[-1][0] or len(tries) > 2:
                raise capture.CaptureError("slow")
            Path(next(a for a in argv if a.startswith("--screenshot=")).split("=", 1)[1]).write_bytes(b"png")
            return 0, ""

        with TemporaryDirectory() as temp:
            page = ("http://localhost:8000/", "desktop", 100, False, Path(temp) / "o.png")
            capture.shoot(*page, runner=hangs, chrome="/chrome")
            self.assertEqual(tries, [(True, capture.SMOOTH_TIMEOUT), (False, capture.TIMEOUT)])
            with self.assertRaises(capture.CaptureError):
                capture.shoot(*page, runner=hangs, chrome="/chrome")
            self.assertEqual(len(tries), 4)

    def test_the_headless_shell_comes_before_the_owners_chrome(self):
        with TemporaryDirectory() as home:
            with mock.patch.object(capture, "CHROME_APP", "/bin/sh"):
                self.assertEqual(capture.find_chrome(home), "/bin/sh")
                for build in ("999", "1234"):
                    shell = Path(home) / "Library/Caches/ms-playwright" / ("chromium_headless_shell-" + build) / "mac/chrome-headless-shell"
                    shell.parent.mkdir(parents=True)
                    shell.touch(mode=0o755)
                self.assertEqual(capture.find_chrome(home), str(shell))

    def test_only_browsers_whose_takama_has_gone_are_leftovers(self):
        ours = "/x/Chrome --headless=new --user-data-dir=/var/T/takama-shot-ab --screenshot=/o.png http://localhost/"
        self.assertEqual(capture.leftovers("\n".join((
            "  10     1 " + ours,
            "  11   500 " + ours,
            "  12     1 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "  13     1 /x/crashpad_handler --database=/var/T/takama-shot-ab/Crashpad",
            "  14     1 /x/Chrome --user-data-dir=/Users/o/Chrome --screenshot=/o.png"))), [10])

    def test_the_limiter_allows_thirty_an_hour_per_agent(self):
        now = [1000.0]
        limiter = capture.Limiter(clock=lambda: now[0])
        for _ in range(30):
            limiter.take("a")
        with self.assertRaises(capture.CaptureError):
            limiter.take("a")
        limiter.take("b")
        now[0] += 3601
        limiter.take("a")


class ToolTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = CoordinationStore(self.root / "state")
        self.addCleanup(self.store.close)
        self.s = studio.Studio(self.store, threads.ThreadBook(self.store), None, None, vault=self.root)
        self.viewer = viewer.Viewer(self.root)
        for world in ("w", "q"):
            (self.root / "Projects" / world).mkdir(parents=True)
            self.s.add_world(world, self.root / "Projects" / world)
        (self.root / "Desk").mkdir()
        self.s.add_world("desk", self.root / "Desk")
        self.s.register("a", name="A", role="pm", world="w", provider="fake")
        self.s.register("m", name="M", role="main", world="desk", provider="fake")
        capture.LIMITER.seen.clear()
        self.calls = []
        patch = mock.patch("work.capture.shoot", side_effect=self.fake)
        patch.start()
        self.addCleanup(patch.stop)
        for target in ("work.media_preview.image_preview",):
            p = mock.patch(target, return_value=(b"jpeg", "caption"))
            p.start()
            self.addCleanup(p.stop)

    def fake(self, url, size, wait, full, out):
        self.calls.append((url, size, wait, full))
        Path(out).write_bytes(b"png")
        return Path(out)

    def call(self, caller="a", **args):
        return spatial.tool(self.s, self.viewer, caller, "screenshot", args)

    def page(self, rel="Projects/w/index.html"):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("<p>hi</p>")
        return rel

    def test_a_loopback_url_is_saved_in_the_projects_screens_folder(self):
        out = self.call(url="http://127.0.0.1:8123/page", size="phone")
        self.assertRegex(out["saved"], r"^Projects/w/WIP/Screens/\d{4}-\d\d-\d\d \d{4} 127-0-0-1-8123-page\.png$")
        self.assertEqual((self.root / out["saved"]).read_bytes(), b"png")
        self.assertEqual(self.calls, [("http://127.0.0.1:8123/page", "phone", 1500, False)])
        self.assertEqual(out["jpeg"], "anBlZw==")
        self.assertIn(out["saved"], out["notice"])

    def test_main_saves_in_its_desk_folder(self):
        self.assertTrue(self.call("m", url="http://localhost:8123/")["saved"].startswith("Desk/WIP/Screens/"))

    def test_refusals_never_start_chrome(self):
        for args in ({"url": "http://example.com/"}, {"url": "http://127.0.0.1:7387/"},
                     {"url": "http://127.0.0.1:%d/" % self.viewer.port} if self.viewer.port else {"url": "http://localhost:7388/"},
                     {"path": "Me/secret.html"}, {"path": "../x.html"}, {"path": "Projects/q/x.html"},
                     {"path": "Projects/w/missing.html"}, {}, {"url": "http://localhost:80/", "path": "x.html"},
                     {"url": "http://localhost:80/", "wait_ms": 99999}):
            with self.assertRaises(studio.ToolError, msg=str(args)):
                self.call(**args)
        self.page("Projects/q/x.html")
        with self.assertRaises(studio.ToolError):
            self.call(path="Projects/q/x.html")
        self.assertEqual(self.calls, [])

    def test_a_vault_page_is_served_only_through_the_read_scope(self):
        rel = self.page()
        self.page("Me/secret.md")
        seen = {}

        def fetch(url, size, wait, full, out):
            seen["url"] = url
            seen["page"] = urllib.request.urlopen(url).read()
            for blocked in ("Me/secret.md", "../state", ".hidden"):
                try:
                    urllib.request.urlopen(url.rsplit("/", 1)[0].rsplit("/", 2)[0] + "/" + blocked)
                    seen["leak"] = blocked
                except urllib.error.HTTPError as exc:
                    seen[blocked] = exc.code
            Path(out).write_bytes(b"png")

        with mock.patch("work.capture.shoot", side_effect=fetch):
            out = self.call(path=rel)
        self.assertTrue(seen["url"].startswith("http://127.0.0.1:"))
        self.assertTrue(seen["url"].endswith("/Projects/w/index.html"))
        self.assertEqual(seen["page"], b"<p>hi</p>")
        self.assertNotIn("leak", seen)
        self.assertEqual(seen["Me/secret.md"], 404)
        self.assertTrue(out["saved"].endswith("index.png"))

    def test_pictures_come_back_without_chrome_and_pdfs_are_refused_plainly(self):
        (self.root / "Projects/w/p.png").write_bytes(b"x")
        out = self.call(path="Projects/w/p.png")
        self.assertIsNone(out["saved"])
        self.assertEqual(self.calls, [])
        (self.root / "Projects/w/d.pdf").write_bytes(b"%PDF")
        with self.assertRaisesRegex(studio.ToolError, "PDF"):
            self.call(path="Projects/w/d.pdf")

    def test_thirty_screenshots_an_hour(self):
        for _ in range(30):
            self.call(url="http://localhost:8123/")
        with self.assertRaisesRegex(studio.ToolError, "30 screenshots"):
            self.call(url="http://localhost:8123/")
        self.assertEqual(len(self.calls), 30)

    def test_hotaru_looks_as_often_as_his_energy_allows(self):
        self.s.register(resident_home.AGENT, name="Hotaru", role="pm", world="w", provider="fake")
        for _ in range(31):
            spatial.screenshot(self.s, self.viewer, resident_home.AGENT, {"url": "http://localhost:8123/"})
        self.assertEqual(len(self.calls), 31)

    def test_a_full_folder_still_shows_the_screenshot(self):
        with mock.patch.object(spatial, "SCREENS_FILES", 1):
            self.assertTrue(self.call(url="http://localhost:8123/")["saved"])
            out = self.call(url="http://localhost:8123/")
        self.assertIsNone(out["saved"])
        self.assertIn("not saved", out["notice"])
        self.assertTrue(out["jpeg"])
        self.assertEqual(len(list((self.root / "Projects/w/WIP/Screens").iterdir())), 1)

    def test_a_failed_screenshot_is_a_plain_tool_error(self):
        with mock.patch("work.capture.shoot", side_effect=capture.CaptureError("No Chrome found")):
            with self.assertRaisesRegex(studio.ToolError, "No Chrome"):
                self.call(url="http://localhost:8123/")

    def test_screens_folder_through_a_link_is_refused(self):
        outside = self.root / "elsewhere"
        outside.mkdir()
        (self.root / "Projects/w/WIP").symlink_to(outside)
        with self.assertRaises(studio.ToolError):
            self.call(url="http://localhost:8123/")
        self.assertEqual(list(outside.iterdir()), [])


class McpTests(TestCase):
    def test_screenshot_is_listed_and_its_image_is_attached(self):
        self.assertIn("screenshot", takama_mcp.SPATIAL_TOOLS)
        self.assertIn("screenshot", [t["name"] for t in takama_mcp.TOOLS])
        reply = takama_mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "screenshot", "arguments": {}}},
                                  call=lambda n, a: {"result": {"jpeg": "QUJD", "saved": "x.png"}})
        content = reply["result"]["content"]
        self.assertEqual(content[1], {"type": "image", "mimeType": "image/jpeg", "data": "QUJD"})
        self.assertNotIn("QUJD", content[0]["text"])
