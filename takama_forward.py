"""The forwarder between a boxed Hermes and the service that runs its model: it adds the key, counts the cost and stops at the
daily limit.

    <Hermes's python> -I -B takama_forward.py <config.json>            serves on a free local port
    <Hermes's python> -I -B takama_forward.py --check <service>        exits 0 when Hermes has a key for it

It runs outside the box with Hermes's own Python, which finds the key in the profile named by ``HERMES_HOME``. The first
line on stdin is the token the box must send; the end of stdin stops it. The config is
``{"limit": dollars a day, "spent": file, "hide": {text: replacement}, "service": hermes_service.Service.forwarded(),
"upstream": only in tests}``. The service is read once, at the start, so the key goes to one address only.
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import hmac
import json
import os
from pathlib import Path
import sys
import threading
import time
import urllib.error
import urllib.request

ANSWER = 32_000  # most tokens of one answer, thinking included
PICTURE = 1500  # tokens counted for one picture before the real number is known
KEPT = 60  # days of spending kept
WAIT = 180  # seconds for the service


# -- what it costs ---------------------------------------------------------------------------------

def rate(cheaper, now):
    """The part of the full price that counts now. ``cheaper`` holds the UTC hours of full price, and whether weekends have any."""
    if not cheaper:
        return 1
    t = time.gmtime(now)
    full = any(begin <= t.tm_hour < end for begin, end in cheaper["except_utc"])
    return 1 if full and not (cheaper["weekends"] and t.tm_wday >= 5) else cheaper["times"]


def _cached(use):
    """The tokens read from the cache, as DeepSeek or as OpenAI and most others report them."""
    details = use.get("prompt_tokens_details")
    return use.get("prompt_cache_hit_tokens") or (details.get("cached_tokens") if isinstance(details, dict) else 0) or 0


def price(model, use, now):
    """Dollars for one answer, from the token counts the service reports. ``model`` has its ``price`` and when it is ``cheaper``."""
    p, cached = model["price"], _cached(use)
    fresh = (use.get("prompt_tokens") or 0) - cached
    return rate(model.get("cheaper"), now) * (fresh * p["input"] + cached * p["cached"]
                                              + (use.get("completion_tokens") or 0) * p["output"]) / 1e6


def most(model, body, now):
    """The most a request can cost: nothing in the cache and the longest answer."""
    words = pictures = 0
    for text in _texts(body):
        if text.startswith("data:"):
            pictures += 1
        else:
            words += len(text) + 8
    return price(model, {"prompt_tokens": words // 3 + pictures * PICTURE, "completion_tokens": body["max_tokens"]}, now)


class Spending:
    """Dollars for each local day, in one file that only this program writes."""

    def __init__(self, path):
        self.path = path

    def read(self):
        try:
            with open(self.path, encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return {}

    def add(self, dollars, now, **more):
        """Add to today. It is on disk before the request leaves, so a stop halfway still counts."""
        data, day = self.read(), time.strftime("%Y-%m-%d", time.localtime(now))
        days = data.get("days", {})
        days[day] = round(max(0, days.get(day, 0) + dollars), 6)
        data.update(more, days=dict(sorted(days.items())[-KEPT:]))
        with open(self.path + ".new", "w", encoding="utf-8", opener=lambda p, f: os.open(p, f, 0o600)) as out:
            json.dump(data, out)
        os.replace(self.path + ".new", self.path)

    def today(self, now):
        return self.read().get("days", {}).get(time.strftime("%Y-%m-%d", time.localtime(now)), 0)


# -- what leaves -----------------------------------------------------------------------------------

def _texts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, dict)):
        for item in value.values() if isinstance(value, dict) else value:
            yield from _texts(item)


def without(value, hide):
    """The same request with each text in ``hide`` replaced. Pictures are left as they are."""
    if isinstance(value, str):
        if not value.startswith("data:"):
            for text, instead in hide.items():
                value = value.replace(text, instead)
        return value
    if isinstance(value, list):
        return [without(item, hide) for item in value]
    return {key: without(item, hide) for key, item in value.items()} if isinstance(value, dict) else value


class _Stay(urllib.request.HTTPRedirectHandler):
    """Follows no redirect: the key goes to one address only."""

    def redirect_request(self, *_):
        return None


def _usage(line):
    """The token counts in one line of an answer, or None."""
    if b'"usage"' not in line:
        return None
    try:
        return json.loads(line[6:] if line.startswith(b"data: ") else line).get("usage")
    except (ValueError, AttributeError):
        return None


OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay).open


# -- serving ---------------------------------------------------------------------------------------

def serve(config_path, token, key, ready):
    """Answer one request after another, so two can't pass the limit together."""
    with open(config_path, encoding="utf-8") as handle:
        config = json.load(handle)
    models, to = config["service"]["models"], config.get("upstream") or config["service"]["url"]
    largest = [0]  # tokens of the largest request since the start: how full his session is

    class Forward(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def refuse(self, code, text):
            body = json.dumps({"error": {"message": text}}).encode()
            self.send_response(code)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self.refuse(404, "only chat")

        def do_POST(self):
            now = time.time()
            raw = self.rfile.read(int(self.headers.get("content-length") or 0))
            if not hmac.compare_digest(self.headers.get("authorization") or "", "Bearer " + token):
                return self.refuse(401, "wrong token")
            if not self.path.endswith("/chat/completions"):
                return self.refuse(404, "only chat")
            with open(config_path, encoding="utf-8") as handle:
                config = json.load(handle)
            body = without(json.loads(raw), config.get("hide") or {})
            model = models.get(body.get("model")) if isinstance(body.get("model"), str) else None
            if model is None:
                return self.refuse(403, "TAKAMA knows the price of " + ", ".join(models) + " only")
            body["max_tokens"] = min(body.get("max_tokens") or ANSWER, ANSWER)
            if body.get("stream"):
                body["stream_options"] = {"include_usage": True}
            book, held = Spending(config["spent"]), most(model, body, now)
            if book.today(now) + held > config["limit"]:
                book.add(0, now, stopped=now, stopped_at=config["limit"])
                return self.refuse(402, "today's money is used up")
            book.add(held, now)
            use = self.forward(body)
            if use is not None:
                largest[0] = max(largest[0], (use.get("prompt_tokens") or 0) + (use.get("completion_tokens") or 0))
                book.add(price(model, use, now) - held, now, size=largest[0])

        def forward(self, body):
            """Pass the request on and the answer back. Returns the token counts, zero when the service refused, or None when
            they never came and the held amount stays counted."""
            request = urllib.request.Request(to + "/chat/completions", json.dumps(body).encode(), {
                "content-type": "application/json", "authorization": "Bearer " + key})
            use = None
            try:
                with OPEN(request, timeout=WAIT) as answer:
                    self.send_response(answer.status)
                    self.send_header("content-type", answer.headers.get("content-type", "application/json"))
                    self.end_headers()
                    for line in answer if body.get("stream") else [answer.read()]:
                        use = _usage(line) or use
                        self.wfile.write(line)
                        self.wfile.flush()
            except urllib.error.HTTPError as exc:
                self.refuse(exc.code, exc.read().decode("utf-8", "replace")[:600].replace(key, "[key]"))
                return {"prompt_tokens": 0}
            except OSError:
                pass
            return use

    server = HTTPServer(("127.0.0.1", 0), Forward)
    ready(server.server_address[1])
    server.serve_forever()


def find_key(service):
    """The profile's key for the service, found by Hermes's own code. It stays in this program."""
    sys.path.insert(0, str(Path(sys.executable).parents[2]))
    from hermes_cli.auth import resolve_api_key_provider_credentials
    return resolve_api_key_provider_credentials(service).get("api_key") or ""


def main(argv):
    if argv[1] == "--check":
        return 0 if find_key(argv[2]) else 1
    with open(argv[1], encoding="utf-8") as handle:
        config = json.load(handle)
    key = "none" if config.get("upstream") else find_key(config["service"]["provider"])
    if not key:
        return 1
    token = sys.stdin.readline().strip()
    if len(token) < 32:
        return 2
    threading.Thread(target=serve, args=(argv[1], token, key, lambda port: print("ready " + str(port), flush=True)),
                     daemon=True).start()
    sys.stdin.read()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
