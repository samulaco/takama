"""The forwarder between a boxed Hermes and its paid service: what it lets through, what it counts, and where it stops."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import calendar
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

from agents import hermes_service
import takama_forward as forward

CODE = Path(forward.__file__).parent
TOKEN = "t" * 43
SERVICE = hermes_service.read().forwarded()  # as providers.json has it
FLASH = SERVICE["models"]["deepseek-flash"]


class Model(BaseHTTPRequestHandler):
    """A pretend service. The server keeps what it was asked; ``answer`` says how it replies."""
    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.server.asked.append({"auth": self.headers["authorization"], **body})
        if self.server.answer == "refuse":
            self.send_response(429)
            self.end_headers()
            return self.wfile.write(b"slow down")
        use = {"prompt_tokens": 1000, "completion_tokens": 100, "prompt_cache_hit_tokens": 400}
        self.send_response(200)
        self.end_headers()
        if not body.get("stream"):
            return self.wfile.write(json.dumps({"choices": [], "usage": use}).encode())
        self.wfile.write(b'data: {"choices": [{"delta": {"content": "hello"}}]}\n\n')
        if self.server.answer == "full":
            self.wfile.write(b"data: " + json.dumps({"choices": [], "usage": use}).encode() + b"\n\ndata: [DONE]\n\n")


class Prices(unittest.TestCase):
    def test_the_price_is_half_outside_the_peak_hours(self):
        def at(day, hour):
            return calendar.timegm((2026, 12, day, hour, 30, 0))
        cheaper = FLASH["cheaper"]
        self.assertEqual([forward.rate(cheaper, at(23, h)) for h in (0, 1, 3, 4, 6, 9, 10)], [.5, 1, 1, .5, 1, 1, .5])
        self.assertEqual(forward.rate(cheaper, at(26, 2)), .5, "a Saturday has no peak")
        self.assertEqual(forward.rate({**cheaper, "weekends": False}, at(26, 2)), 1)
        self.assertEqual(forward.rate(None, at(23, 0)), 1, "most services cost the same at every hour")

    def test_what_was_in_the_cache_costs_less(self):
        peak = calendar.timegm((2026, 12, 23, 2, 0, 0))
        self.assertAlmostEqual(forward.price(FLASH, {"prompt_tokens": 1e6}, peak), .30)
        for cached in ({"prompt_cache_hit_tokens": 1e6}, {"prompt_tokens_details": {"cached_tokens": 1e6}}):
            self.assertAlmostEqual(forward.price(FLASH, {"prompt_tokens": 1e6, **cached}, peak), .006, msg="as each service says it")
        self.assertAlmostEqual(forward.price(FLASH, {"prompt_tokens": 1e6, "prompt_tokens_details": None}, peak), .30)
        self.assertAlmostEqual(forward.price(FLASH, {"completion_tokens": 1e6}, peak), 1.20)


class Forwarding(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.model = HTTPServer(("127.0.0.1", 0), Model)
        self.model.asked, self.model.answer = [], "full"
        threading.Thread(target=self.model.serve_forever, daemon=True).start()
        self.addCleanup(self.model.server_close)
        self.addCleanup(self.model.shutdown)
        self.config(limit=1.0)
        self.run_ = subprocess.Popen([sys.executable, "-I", "-B", str(CODE / "takama_forward.py"), str(self.root / "forward.json")],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop)
        self.run_.stdin.write(TOKEN + "\n")
        self.run_.stdin.flush()
        self.port = self.run_.stdout.readline().split()[1]

    def stop(self):
        self.run_.stdin.close()
        self.assertEqual(self.run_.wait(timeout=5), 0, "the end of its input stops it")
        self.run_.stdout.close()

    def config(self, limit):
        (self.root / "forward.json").write_text(json.dumps({
            "limit": limit, "spent": str(self.root / "spent.json"), "hide": {"/Users/owner": "~"}, "service": SERVICE,
            "upstream": "http://127.0.0.1:" + str(self.model.server_address[1])}))

    def ask(self, token=TOKEN, path="/v1/chat/completions", **body):
        body = {"model": "deepseek-flash", "messages": [{"role": "user", "content": "hi"}], **body}
        request = urllib.request.Request("http://127.0.0.1:" + self.port + path, json.dumps(body).encode(),
                                         {"authorization": "Bearer " + token})
        try:
            with urllib.request.urlopen(request, timeout=5) as answer:
                return answer.status, answer.read().decode()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode()

    def spent(self):
        return json.loads((self.root / "spent.json").read_text())

    def today(self):
        self.ask(token="x" * 43)  # it answers one after another, so the last one is counted by now
        return self.spent()["days"][time.strftime("%Y-%m-%d")]

    def test_it_passes_a_question_on_and_counts_its_real_cost(self):
        code, text = self.ask(stream=True, max_tokens=90000)
        self.assertEqual(code, 200)
        self.assertIn("hello", text)
        sent = self.model.asked[0]
        self.assertEqual((sent["max_tokens"], sent["stream_options"]), (forward.ANSWER, {"include_usage": True}))
        use = {"prompt_tokens": 1000, "completion_tokens": 100, "prompt_cache_hit_tokens": 400}
        self.assertAlmostEqual(self.today(), forward.price(FLASH, use, time.time()), places=5)
        self.assertEqual(self.spent()["size"], 1100)
        self.ask()
        self.assertGreater(self.today(), forward.price(FLASH, use, time.time()), "each answer adds to the day")

    def test_the_owners_home_folder_is_left_out_of_what_leaves(self):
        self.ask(messages=[{"role": "user", "content": [{"type": "text", "text": "in /Users/owner/x"},
                                                        {"type": "image_url", "image_url": {"url": "data:/Users/owner"}}]}])
        parts = self.model.asked[0]["messages"][0]["content"]
        self.assertEqual(parts[0]["text"], "in ~/x")
        self.assertEqual(parts[1]["image_url"]["url"], "data:/Users/owner", "a picture's own bytes stay as they are")

    def test_it_refuses_a_wrong_token_another_model_and_another_address(self):
        self.assertEqual(self.ask(token="x" * 43)[0], 401)
        self.assertEqual(self.ask(model="deepseek-pro")[0], 403)
        self.assertEqual(self.ask(path="/v1/embeddings")[0], 404)
        self.assertEqual(self.model.asked, [])

    def test_the_daily_limit_stops_before_the_question_leaves_and_a_new_one_counts_at_once(self):
        self.config(limit=.001)
        code, text = self.ask()
        self.assertEqual((code, self.model.asked), (402, []))
        self.assertIn("used up", text)
        self.assertAlmostEqual(self.spent()["stopped"], time.time(), delta=5)
        self.assertEqual(self.spent()["stopped_at"], .001)
        self.config(limit=1)
        self.assertEqual(self.ask()[0], 200)

    def test_an_answer_cut_short_counts_the_most_it_could_have_cost(self):
        self.model.answer = "cut"
        self.ask(stream=True)
        self.assertGreater(self.today(), .004)

    def test_a_refusal_from_deepseek_costs_nothing(self):
        self.model.answer = "refuse"
        self.assertEqual(self.ask()[0], 429)
        self.assertEqual(self.today(), 0)

    def test_a_pretend_model_never_gets_the_key(self):
        self.ask()
        self.assertEqual(self.model.asked[0]["auth"], "Bearer none")


if __name__ == "__main__":
    unittest.main()
