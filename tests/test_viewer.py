"""The built-in viewer: what it opens, keys, headers and hostile pages."""
import http.client
import json
import os
import re
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from agents import delivery
import host as host_mod
from studio import studio as studio_mod
from core import threads
from work import viewer as viewer_mod
from core.coordination_store import CoordinationStore
from core.turns import TurnReceipts
from host_case import AnyHost, fake_mailroom


class HostCase(AnyHost):
    """A real host over a throwaway vault, with fake providers."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = Path(os.path.realpath(self.tmp.name)) / "vault"
        self.vault.mkdir()
        self.store = CoordinationStore(Path(self.tmp.name) / "state")
        self.mail = fake_mailroom()
        deliverer = delivery.Deliverer({}, None, TurnReceipts(self.store))
        self.studio = studio_mod.Studio(self.store, threads.ThreadBook(self.store), self.mail, deliverer,
                                        vault=self.vault)
        self.studio.register("agt_worker", name="designer", role="worker", world=None, provider="fake", session="s")
        self.tokens = host_mod.Tokens(self.store)
        self.host = host_mod.Host(self.studio, self.tokens, vault=self.vault)
        self.serve()

def build(root):
    files = {
        "Projects/Night Ferry/Night Ferry.md": "---\ntype: project\n---\n\n# Night Ferry\n\n## What It Is\n\nA short film.\n",
        "Projects/Night Ferry/WIP/poster-v1.png": "png1",
        "Projects/Night Ferry/WIP/poster-v2.png": "png2",
        "Projects/Night Ferry/WIP/take.html": '<h1>Take</h1><a href="https://example.com/?leak=1">out</a>'
                                              '<a href="#notes">notes</a><meta http-equiv="refresh" content="0;url=https://e">'
                                              '<img src="poster-v1.png">',
        "Projects/Night Ferry/WIP/clip.mp4": "0123456789",
        "Projects/Night Ferry/Notes/Lookdev.md": "# Lookdev\n\nWarm.\n",
        "Projects/Night Ferry/.obsidian/workspace.json": "{}",
        "Decisions/Secret.md": "protected",
        "Me/Me.md": "private",
        "outside.txt": "x",
    }
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


class BuiltVault(unittest.TestCase):
    """A throwaway vault holding the files above (no tests of its own)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(os.path.realpath(self.tmp.name))
        self.vault = self.root / "vault"
        build(self.vault)
        (self.root / "host").mkdir()

    def tearDown(self):
        self.tmp.cleanup()


# -- what it opens ---------------------------------------------------------------------------------

class ViewerFiles(BuiltVault):
    def setUp(self):
        super().setUp()
        self.now = [1000.0]
        self.v = viewer_mod.Viewer(self.vault, host_dir=self.root / "host", clock=lambda: self.now[0], main_port=7375)

    def test_it_refuses_what_it_must_not_show(self):
        for bad in ("../outside.txt", "Projects/Night Ferry/.obsidian/workspace.json", "Decisions/Secret.md",
                    "Me/Me.md", "/etc/passwd", "~/x", "Projects/Night Ferry/WIP/missing.png"):
            with self.assertRaises(viewer_mod.ViewerError, msg=bad):
                self.v.resolve(bad)
        os.symlink(self.root / "outside", self.vault / "Projects/Night Ferry/link")
        (self.root / "outside").mkdir()
        (self.root / "outside" / "a.txt").write_text("a")
        with self.assertRaises(viewer_mod.ViewerError):
            self.v.resolve("Projects/Night Ferry/link/a.txt")

    def test_a_different_letter_case_is_still_protected(self):
        scope = self.v.scope
        for alias in ("me/Me.md", "ME/me.md", "decisions/Secret.md", "security.md", "Projects/Night Ferry/.OBSIDIAN/x"):
            self.assertIsNotNone(scope.tier(self.vault / alias), alias)
        self.assertEqual(scope.tier(Path(str(self.root / "host" / "x").replace("/host/", "/HOST/"))), "never", "the host too")
        for alias in ("me/Me.md", "decisions/Secret.md"):
            with self.assertRaises(viewer_mod.ViewerError, msg=alias):
                self.v.resolve(alias)

    def test_listing_hides_hidden_and_protected_entries(self):
        names = [e["name"] for e in self.v.listing("")["entries"]]
        self.assertIn("Projects", names)
        self.assertNotIn("Decisions", names)
        self.assertNotIn("Me", names)
        project = [e["name"] for e in self.v.listing("Projects/Night Ferry")["entries"]]
        self.assertNotIn(".obsidian", project)
        self.assertEqual(project[:2], ["Notes", "WIP"], "folders first")

    def test_text_and_versions(self):
        self.assertIn("Warm.", self.v.text("Projects/Night Ferry/Notes/Lookdev.md")["text"])
        with self.assertRaises(viewer_mod.ViewerError):
            self.v.text("Projects/Night Ferry/WIP/poster-v1.png")
        info = self.v.info("Projects/Night Ferry/WIP/poster-v2.png")
        self.assertEqual(info["kind"], "image")
        self.assertEqual(sorted(info["versions"]), ["Projects/Night Ferry/WIP/poster-v1.png",
                                                    "Projects/Night Ferry/WIP/poster-v2.png"])
        self.assertEqual(viewer_mod.version_stem("Take 03.mov"), "take")
        self.assertEqual(viewer_mod.version_stem("poster_v12.png"), "poster")

    def test_wikilinks_resolve_like_obsidian(self):
        self.assertEqual(self.v.resolve_link("Lookdev"), "Projects/Night Ferry/Notes/Lookdev.md")
        self.assertEqual(self.v.resolve_link("Notes/Lookdev#Grade|the lookdev"), "Projects/Night Ferry/Notes/Lookdev.md")
        self.assertEqual(self.v.resolve_link("Lookdev", near="Projects/Night Ferry/Notes"),
                         "Projects/Night Ferry/Notes/Lookdev.md")
        with self.assertRaises(viewer_mod.ViewerError):
            self.v.resolve_link("Secret")

    def test_recent_finds_the_newest_files(self):
        recent = self.v.recent("Projects/Night Ferry/WIP", kinds={"image"})
        self.assertEqual({r["name"] for r in recent}, {"poster-v1.png", "poster-v2.png"})

    def test_keys_expire_and_stay_in_their_folder(self):
        issued = self.v.issue("Projects/Night Ferry/WIP/take.html")
        full, _ = self.v.lookup(issued["key"], "poster-v1.png")
        self.assertEqual(full.name, "poster-v1.png", "a page's own assets load")
        self.assertEqual(self.v.lookup(issued["key"], "../Notes/Lookdev.md"), (None, None))
        self.assertEqual(self.v.lookup(issued["key"], ".hidden"), (None, None))
        self.assertEqual(self.v.lookup("vk_unknown", "take.html"), (None, None))
        self.now[0] += viewer_mod.KEY_TTL + 1
        self.assertEqual(self.v.lookup(issued["key"], "take.html"), (None, None))
        with self.assertRaises(viewer_mod.ViewerError):
            self.v.issue("Projects/Night Ferry/WIP/take.html", scripts="yes")

    def test_html_is_cleaned_of_ways_out(self):
        cleaned = viewer_mod.clean_html(
            '<A HREF="https://x/?d=1" ping="https://p" onclick="go()">x</A><a href="#top">t</a>'
            '<base href="https://evil/"><meta http-equiv="Refresh" content="0;url=https://e">'
            '<form action="https://e"><input name="q"></form><area href="//e">'
            "<script>document.write('<a href=https://x>')</script>")
        self.assertNotIn("https://x/?d=1", cleaned)
        self.assertNotIn("ping", cleaned)
        self.assertNotIn("onclick", cleaned)
        self.assertNotIn("<base", cleaned)
        self.assertNotIn("refresh", cleaned.lower())
        self.assertNotIn("action=", cleaned)
        self.assertNotIn("//e", cleaned.replace("https://x>", ""))
        self.assertIn('href="#top"', cleaned)
        inline = viewer_mod.clean_html('<svg><a xlink:href="https://x.example">x</a><a xlink:href="#in">i</a></svg>')
        self.assertNotIn("x.example", inline, "xlink:href in an inline SVG is a link too")
        self.assertIn('xlink:href="#in"', inline)
        self.assertIn("document.write", cleaned, "script text passes through; the CSP keeps it from running")


# -- the viewer's port -----------------------------------------------------------------------------

class ViewerPort(BuiltVault):
    def setUp(self):
        super().setUp()
        self.v = viewer_mod.Viewer(self.vault, host_dir=self.root / "host", main_port=7375)
        self.server = self.v.serve(0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        super().tearDown()

    def get(self, path, *, host=None, headers=None, method="GET"):
        conn = http.client.HTTPConnection("127.0.0.1", self.v.port, timeout=10)
        conn.request(method, path, headers={"Host": host or "127.0.0.1:" + str(self.v.port), **(headers or {})})
        response = conn.getresponse()
        body = response.read()
        conn.close()
        return response, body

    def page(self, issued):
        """A served page's policy and its text."""
        response, body = self.get(issued["url"])
        return response.getheader("Content-Security-Policy"), body.decode("utf-8")

    def test_a_page_is_served_sandboxed_without_network_or_scripts(self):
        issued = self.v.issue("Projects/Night Ferry/WIP/take.html")
        response, body = self.get(issued["url"])
        self.assertEqual(response.status, 200)
        csp = response.getheader("Content-Security-Policy")
        for part in ("sandbox;", "script-src 'none'", "connect-src 'none'", "form-action 'none'",
                     "frame-ancestors http://127.0.0.1:7375 http://localhost:7375", "default-src 'none'",
                     "img-src http://127.0.0.1:" + str(self.v.port) + "/v/" + issued["key"] + "/ "):
            self.assertIn(part, csp)
        self.assertNotIn("'self'", csp, "a sandboxed page has no origin of its own: assets come from its key folder")
        self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
        self.assertNotIn(b"example.com", body)
        self.assertNotIn(b"refresh", body.lower())
        self.assertIn(b'href="#notes"', body)

    def test_a_page_with_notes_runs_only_takamas_own_script(self):
        issued = self.v.issue("Projects/Night Ferry/WIP/take.html", notes=True)
        csp, body = self.page(issued)
        nonce = re.search(r"script-src 'nonce-([\w-]+)'", csp).group(1)
        self.assertNotIn("'unsafe-inline'", csp.split("script-src", 1)[1].split(";", 1)[0], "the page's own scripts stay blocked")
        self.assertEqual(body.count('nonce="' + nonce + '"'), 1)
        self.assertIn("connect-src 'none'", csp)
        self.assertNotIn(nonce, self.page(issued)[0], "a new one for each response")
        self.assertNotIn("nonce", self.page(self.v.issue("Projects/Night Ferry/WIP/take.html"))[0], "a page only opened runs nothing")

    def test_scripts_are_a_per_file_switch(self):
        issued = self.v.issue("Projects/Night Ferry/WIP/take.html", scripts=True)
        csp = self.get(issued["url"])[0].getheader("Content-Security-Policy")
        self.assertIn("sandbox allow-scripts", csp)
        self.assertIn("connect-src 'none'", csp, "scripts still cannot reach the network")

    def test_host_check_methods_and_unknown_keys(self):
        issued = self.v.issue("Projects/Night Ferry/WIP/poster-v1.png")
        self.assertEqual(self.get(issued["url"], host="evil.example:80")[0].status, 403)
        self.assertEqual(self.get(issued["url"], method="POST")[0].status, 405)
        self.assertEqual(self.get("/v/vk_nope/poster-v1.png")[0].status, 404)
        self.assertEqual(self.get(issued["url"].rsplit("/", 1)[0] + "/%2e%2e/Notes/Lookdev.md")[0].status, 404)
        response, body = self.get(issued["url"])
        self.assertEqual((response.status, body, response.getheader("Content-Type")), (200, b"png1", "image/png"))

    def test_video_supports_ranges(self):
        issued = self.v.issue("Projects/Night Ferry/WIP/clip.mp4")
        response, body = self.get(issued["url"], headers={"Range": "bytes=2-5"})
        self.assertEqual((response.status, body), (206, b"2345"))
        self.assertEqual(response.getheader("Content-Range"), "bytes 2-5/10")
        self.assertEqual(self.get(issued["url"], headers={"Range": "bytes=50-60"})[0].status, 416)

    def test_a_small_copy_is_made_once_and_again_when_the_file_changes(self):
        still, clip = "Projects/Night Ferry/WIP/still.png", "Projects/Night Ferry/WIP/clip.mp4"
        (self.vault / still).write_bytes(b"\x89PNG whole")
        with mock.patch.object(viewer_mod.media_preview, "small", side_effect=[b"\xff\xd8one", b"\x89PNGtwo", RuntimeError(), RuntimeError()]) as make:
            url = self.v.issue(still)["url"]
            for _ in range(2):
                response, body = self.get(url + "?small")
                self.assertEqual((response.getheader("Content-Type"), body), ("image/jpeg", b"\xff\xd8one"))
            self.assertIn("sandbox", response.getheader("Content-Security-Policy"))
            self.assertEqual(self.get(url)[1], b"\x89PNG whole", "the file itself, without ?small")
            (self.vault / still).write_bytes(b"\x89PNG changed")
            response, body = self.get(url + "?small")
            self.assertEqual((response.getheader("Content-Type"), body), ("image/png", b"\x89PNGtwo"))
            # where none can be made, a picture comes whole and a video has none
            (self.vault / still).write_bytes(b"\x89PNG once more")
            self.assertEqual(self.get(url + "?small")[1], b"\x89PNG once more")
            self.assertEqual(self.get(self.v.issue(clip)["url"] + "?small")[0].status, 204)
            self.assertEqual(make.call_count, 4)

    def test_an_svg_opened_alone_keeps_no_links_out(self):
        svg = self.vault / "Projects/Night Ferry/WIP/logo.svg"
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" xmlns:svg="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">'
                       '<linearGradient id="g"/><a xlink:href="https://evil.example/?x=1"><text>go</text></a>'
                       '<svg:a href="//evil.example">x</svg:a><a href="#g">in</a></svg>')
        response, body = self.get(self.v.issue("Projects/Night Ferry/WIP/logo.svg")["url"])
        text = body.decode()
        self.assertEqual(response.status, 200)
        self.assertNotIn("evil.example", text)
        self.assertIn('href="#g"', text, "links inside the drawing stay")
        self.assertIn("linearGradient", text, "the SVG keeps its own tag spelling")
        self.assertIn("script-src 'none'", response.getheader("Content-Security-Policy"))
        tricky = viewer_mod.clean_svg('<svg xmlns="http://www.w3.org/2000/svg"><a title=">" href="https://evil.example">'
                                      '<rect onclick="x()" width="1" height="1"/></a></svg>')
        self.assertNotIn("evil.example", tricky, "a > inside a quoted attribute does not hide a link")
        self.assertNotIn("onclick", tricky)
        with self.assertRaises(viewer_mod.ViewerError):
            viewer_mod.clean_svg('<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]><svg>&x;</svg>')
        animated = viewer_mod.clean_svg('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">'
                                        '<a><set attributeName="xlink:href" to="https://evil.example"/><text>x</text></a>'
                                        '<rect><animate attributeName="width" to="9"/></rect></svg>')
        self.assertNotIn("evil.example", animated, "animation cannot put a link back")
        self.assertIn("animate", animated, "other animation stays")
        inline = viewer_mod.clean_html('<svg><a><set attributeName="href" to="https://evil.example"/>x</a></svg>')
        self.assertNotIn("evil.example", inline)

    def test_an_empty_file_is_sent_as_empty(self):
        (self.vault / "Projects/Night Ferry/WIP/empty.mp4").write_bytes(b"")
        issued = self.v.issue("Projects/Night Ferry/WIP/empty.mp4")
        response, body = self.get(issued["url"])
        self.assertEqual((response.status, response.getheader("Content-Length"), body), (200, "0", b""))
        clip = self.v.issue("Projects/Night Ferry/WIP/clip.mp4")
        self.assertEqual(self.get(clip["url"], headers={"Range": "bytes=-0"})[0].status, 416)


# -- the page's routes -----------------------------------------------------------------------------

class ViewerThroughRobinApi(HostCase):
    """The page's routes: a key comes only with the owner's token, never with an agent's."""

    def setUp(self):
        super().setUp()
        build(self.vault)
        self.viewer_server = self.host.serve_viewer(0)
        threading.Thread(target=self.viewer_server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.viewer_server.shutdown()
        self.viewer_server.server_close()
        super().tearDown()

    def call(self, method, path, body=None, token="robin"):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=10)
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + (self.host.owner_token if token == "robin" else token)
        conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
        response = conn.getresponse()
        data = json.loads(response.read() or b"{}")
        conn.close()
        return response.status, data

    def test_a_view_key_needs_robins_token(self):
        status, _ = self.call("POST", "/api/owner/view", {"path": "Projects/Night Ferry/WIP/take.html"}, token=None)
        self.assertEqual(status, 401)
        agent_token = self.tokens.issue("agt_worker")
        status, _ = self.call("POST", "/api/owner/view", {"path": "Projects/Night Ferry/WIP/take.html"}, token=agent_token)
        self.assertEqual(status, 401)
        status, data = self.call("POST", "/api/owner/view", {"path": "Projects/Night Ferry/WIP/take.html"})
        self.assertEqual(status, 200)
        self.assertTrue(data["result"]["key"].startswith("vk_"))
        self.assertEqual(data["result"]["port"], self.host.viewer.port)
        status, data = self.call("POST", "/api/owner/view", {"path": "Decisions/Secret.md"})
        self.assertEqual(status, 400)

    def test_reading_routes(self):
        status, data = self.call("GET", "/api/owner/file?path=Projects/Night%20Ferry/Notes/Lookdev.md")
        self.assertEqual((status, data["kind"]), (200, "markdown"))
        status, data = self.call("GET", "/api/owner/files?path=Projects/Night%20Ferry/WIP")
        self.assertIn("poster-v2.png", [e["name"] for e in data["entries"]])
        status, data = self.call("GET", "/api/owner/resolve?link=Lookdev")
        self.assertEqual(data["path"], "Projects/Night Ferry/Notes/Lookdev.md")
        status, data = self.call("GET", "/api/owner/file?path=Me/Me.md")
        self.assertEqual(status, 400)

    def test_every_file_reply_says_who_made_it_and_which_project(self):
        self.studio.add_world("ferry", self.vault / "Projects" / "Night Ferry", name="Night Ferry")
        self.studio.register("agt_pm01", name="PM", role="pm", world="ferry", provider="fake", session="p")
        self.studio.update("agt_worker", world="ferry", parent="agt_pm01", grant=["Projects/Night Ferry/WIP"])
        self.studio.report("agt_worker", "Poster 2.", files=["Projects/Night Ferry/WIP/poster-v2.png"])
        _, text = self.call("GET", "/api/owner/file?path=Projects/Night%20Ferry/Notes/Lookdev.md")
        _, info = self.call("GET", "/api/owner/info?path=Projects/Night%20Ferry/WIP/poster-v2.png")
        _, view = self.call("POST", "/api/owner/view", {"path": "Projects/Night Ferry/WIP/poster-v2.png"})
        self.assertEqual((text["maker"], text["world"]), (None, "ferry"), "nobody reported the notes")
        for reply in (info, view["result"]):
            self.assertEqual(reply["maker"]["agent"], "agt_worker")
            self.assertEqual(reply["maker"]["name"], "designer")
            self.assertEqual(reply["world"], "ferry")
        _, outside = self.call("GET", "/api/owner/info?path=outside.txt")
        self.assertEqual((outside["maker"], outside["world"]), (None, None))

    def test_takes_are_grouped_by_version_before_the_limit(self):
        self.studio.add_world("ferry", self.vault / "Projects" / "Night Ferry", name="Night Ferry")
        wip = self.vault / "Projects" / "Night Ferry" / "WIP"
        (wip / "Other").mkdir()
        (wip / "Other" / "poster-v1.png").write_text("same name, another folder")
        (wip / "poster-v2.pdf").write_text("same stem, another kind")
        for n in range(1, 13):
            (wip / ("frame-%02d.png" % n)).write_text("frame")
        stamp = 1_800_000_000
        for i, name in enumerate(["poster-v1.png", "poster-v2.png"]):
            os.utime(wip / name, (stamp + i, stamp + i))
        _, project = self.call("GET", "/api/owner/project?world=ferry")
        takes = {t["path"]: t for t in project["takes"]}
        poster = takes["Projects/Night Ferry/WIP/poster-v2.png"]
        self.assertEqual(poster["versions"], 2, "v1 and v2 are one take")
        self.assertNotIn("Projects/Night Ferry/WIP/poster-v1.png", takes)
        self.assertEqual(takes["Projects/Night Ferry/WIP/Other/poster-v1.png"]["versions"], 1, "another folder")
        self.assertEqual(takes["Projects/Night Ferry/WIP/poster-v2.pdf"]["kind"], "pdf", "another kind")
        frames = [t for t in project["takes"] if t["name"].startswith("frame-")]
        self.assertEqual((len(frames), frames[0]["versions"]), (1, 12), "twelve frames are one take")
        self.assertIn("Projects/Night Ferry/WIP/take.html", takes, "the limit counts takes, not files")
        self.assertEqual(len({t["group"] for t in project["takes"]}), len(project["takes"]))

    def test_the_page_may_frame_the_viewer_port_only(self):
        csp = host_mod.page_csp(7376)
        self.assertIn("frame-src 'self' http://127.0.0.1:7376 http://localhost:7376", csp)
        self.assertIn("img-src 'self' http://127.0.0.1:7376", csp)
        self.assertIn("connect-src 'self';", csp, "the page itself still talks only to TAKAMA")
        self.assertEqual(host_mod.page_csp(None), host_mod.CSP)


if __name__ == "__main__":
    unittest.main()
