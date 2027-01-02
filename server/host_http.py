"""Host, HTTP: every route, who may call it, and the page's files."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from work import documents as documents_mod
from server import owner_api
from work import pages as pages_mod
from work import pictures as pictures_mod
from work import references as references_mod
from work import skills
from agents import resident_home
from tables import spatial
from core import studio_base
from agents import term as term_mod
from work import versions as versions_mod
from work import viewer as viewer_mod
from server.host_base import (
    CSP, CSP_TERM, MAX_BODY, OWNER_ACTIONS, OWNER_ADDENDUM_ACTIONS, OWNER_STUDIO_ACTIONS, page_csp, PORT,
    STATIC_TYPES, TERM_ACTIONS, UI_DIR, VIEWER_PORT)


# -- requests that only pass something on ----------------------------------------------------------

AGENT_POSTS = (["api", "agent", "notices", "ack"], ["api", "signal", "step"], ["api", "signal", "turn-ended"])  # beside /api/tool/

# name after /api/owner/ -> (size limit, function of the host and the body)
WRITES = {
    "space": (spatial.MAX_BODY, lambda host, body: spatial.owner_write(host.studio, body)),
    "explore": (MAX_BODY, lambda host, body: host.explorer.owner(body)),
    "pdf": (pages_mod.MAX_BODY, lambda host, body: host.pages.save(body)),
    "document": (documents_mod.MAX_BODY, lambda host, body: documents_mod.save(host.studio, host.viewer, body)),
    "picture": (pictures_mod.MAX_BODY, lambda host, body: pictures_mod.save(host.studio, host.viewer, body)),
    "revise": (versions_mod.MAX_BODY, lambda host, body: versions_mod.save(host.studio, host.viewer, body))}


def _read_space(host, first):
    world, since = first("world", "desk"), first("since", "")
    board = spatial.owner_read(host.studio, world, int(since) if since.isdigit() else None, first("board"))
    return board if board.get("unchanged") else {**board, "explorers": host.explorer.view(world)}


def _read_pdf(host, first):
    """A PDF's pages, one of them drawn, or the words in a part of one."""
    path, page = first("path", ""), first("page")
    if page is None:
        return host.pages.info(path)
    try:
        page, width, rect = int(page), int(first("width", "1200")), json.loads(first("rect", "null"))
    except ValueError:
        raise studio_base.ToolError("bad page")
    return host.pages.image(path, page, width) if rect is None else host.pages.words(path, page, rect)


def _read_skills(host, first):
    agent = host.studio.agent(first("agent"))
    world = host.studio.store.tables.get("worlds", {}).get(agent.get("world")) or {}
    return {"skills": skills.for_agent(host.vault, agent, world.get("folder"))}


def _read_file(host, first, read):
    out = read(first("path", ""))
    return {**out, **owner_api.file_context(host.studio, host.vault, out["path"])}


# name after /api/owner/ -> function of the host and ``first(name, default)``, which reads the query
READS = {
    "space": _read_space,
    "state": lambda host, first: host.robin_state(),
    "group": lambda host, first: host.group_view(first("world"), here=first("here") == "1"),
    "context": lambda host, first: host.session_context(first("agent")),
    "cleanup": lambda host, first: owner_api.cleanup_view(host.studio, first("world")),
    "providers": lambda host, first: host.offered(),
    "skills": _read_skills,
    "plans": lambda host, first: host.ask_plans_now(),
    "projects": lambda host, first: owner_api.list_projects(host.studio, host.vault),
    "threads": lambda host, first: owner_api.threads_list(host.studio, first("world")),
    "templates": lambda host, first: owner_api.templates(),
    "project": lambda host, first: owner_api.project_view(host.studio, host.viewer, host.refs, first("world"), workers=host.workers),
    "pdf": _read_pdf,
    "picture": lambda host, first: pictures_mod.read(host.studio, host.viewer, first("path", "")),
    "document": lambda host, first: documents_mod.read(host.studio, host.viewer, first("path", "")),
    "wall": lambda host, first: owner_api.project_wall(host.studio, host.viewer, first("world"), min(1200, int(first("limit", "60"))))}
FILE_READS = {  # these need the viewer
    "files": lambda host, first: host.viewer.listing(first("path", "")),
    "file": lambda host, first: _read_file(host, first, host.viewer.text),
    "info": lambda host, first: _read_file(host, first, host.viewer.info),
    "resolve": lambda host, first: {"path": host.viewer.resolve_link(first("link", ""), first("near"))}}


def fingerprint(payload):
    """A short name for an answer, the same for as long as the answer is. The host's clock (``now``) is left out, so an
    answer in which only the clock moved keeps its name."""
    rest = {k: v for k, v in payload.items() if k != "now"} if isinstance(payload, dict) else payload
    return hashlib.sha256(json.dumps(rest, sort_keys=True).encode("utf-8")).hexdigest()[:16]


class Requests(BaseHTTPRequestHandler):
    """One request to the page's port. ``host`` is set by ``Http.serve``."""

    host = None
    server_version = "TAKAMA/3"

    def log_message(self, *args):
        """Keep requests out of stderr."""
        return

    # -- replies and checks ------------------------------------------------------------------------

    def _reply(self, status, payload, tag=None):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if tag:
            self.send_header("ETag", tag)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def _answer(self, payload):
        """A read's answer. A request that names the answer the page already has (``If-None-Match``) gets 304 and no body
        when that is still the answer, and otherwise the answer with its name (``ETag``)."""
        has = self.headers.get("If-None-Match")
        if has is None:
            return self._reply(200, payload)
        tag = '"' + fingerprint(payload) + '"'
        if has != tag:
            return self._reply(200, payload, tag)
        self.send_response(304)
        self.send_header("ETag", tag)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _token(self):
        value = self.headers.get("Authorization", "")
        return value[7:] if value.startswith("Bearer ") else None

    def _host_ok(self):
        """DNS-rebinding guard: only a Host header naming this loopback port is served."""
        port = str(self.server.server_address[1])
        return self.headers.get("Host", "") in ("127.0.0.1:" + port, "localhost:" + port)

    def _owner_authorized(self):
        return hmac.compare_digest(self._token() or "", self.host.owner_token)

    def _agent(self):
        """The agent whose key this request carries, or None after answering 401."""
        agent_id = self.host.tokens.agent_for(self._token())
        if agent_id is None:
            self._reply(401, {"error": "unknown agent token"})
        return agent_id

    # -- requests that change something ------------------------------------------------------------

    def do_POST(self):
        if not self._host_ok():
            return self._reply(403, {"error": "unexpected Host header"})
        if urlsplit(self.path).path == "/api/owner/upload":
            return self._upload()
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0:
            return self._reply(400, {"error": "bad Content-Length"})
        limit, write = WRITES.get(self.path.removeprefix("/api/owner/"), (MAX_BODY, None))
        if write and not self._owner_authorized():
            return self._reply(401, {"error": "owner token required"})
        if length > limit:
            return self._reply(413, {"error": "request too large"})
        try:
            args = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(args, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return self._reply(400, {"error": "body must be a JSON object"})
        parts = self.path.strip("/").split("/")
        if parts in AGENT_POSTS or (parts[:2] == ["api", "tool"] and len(parts) == 3):
            agent_id = self._agent()
            return None if agent_id is None else self._from_agent(agent_id, parts, args)
        if parts[:2] != ["api", "owner"]:
            return self._reply(404, {"error": "not found"})
        if not self._origin_ok():
            return self._reply(403, {"error": "unexpected Origin"})
        if write:
            try:
                return self._reply(200, write(self.host, args))
            except studio_base.Conflict as exc:
                return self._reply(409, {"error": str(exc)})
            except studio_base.ToolError as exc:
                return self._reply(400, {"error": str(exc)})
            except (ValueError, OSError):
                return self._reply(503, {"error": "TAKAMA could not save this. Your text is still on this page."})
        if not self._owner_authorized():
            return self._reply(401, {"error": "owner token required"})
        if parts[2:] == ["term", "open"]:
            return self._term(lambda: self.host.robin_term_open(args))
        if parts[2:3] == ["term"] and len(parts) == 5 and parts[4] in TERM_ACTIONS:
            return self._term(lambda: self.host.robin_term_action(unquote(parts[3]), parts[4], args))
        if len(parts) == 3 and parts[2] in OWNER_ACTIONS + OWNER_ADDENDUM_ACTIONS + OWNER_STUDIO_ACTIONS:
            return self._robin_action(parts[2], args)
        return self._reply(404, {"error": "not found"})

    def _from_agent(self, agent_id, parts, args):
        """A tool call, a read notice, or a signal from the seat's hooks."""
        host = self.host
        if parts[1] == "tool":
            try:
                return self._reply(200, {"result": host.call_tool(agent_id, parts[2], args)})
            except studio_base.ToolError as exc:
                return self._reply(200, {"error": str(exc)})
            except (KeyError, TypeError, ValueError) as exc:
                return self._reply(400, {"error": "bad arguments: " + type(exc).__name__})
        if parts[1] == "agent":
            return self._reply(200, {"acked": host.notices.ack(agent_id, args.get("ids"))})
        if parts[2] == "step":
            # the step hook of a seat (takama_step.py)
            host.studio.step(agent_id, args.get("doing"))
            if resident_home.is_resident(host.studio.agents().get(agent_id)):
                host.resident.self.saw([args.get("file")])
            why = host.spent(agent_id)
            if why:
                return self._reply(200, {"result": {"messages": [], "more": 0, "end": why}})
            # the Gemini gate takes no messages
            if args.get("take") is False:
                return self._reply(200, {"result": {"messages": [], "more": 0}})
            return self._reply(200, {"result": host.resident.only_his(host.studio.agents().get(agent_id), host.studio.inbox(agent_id))})
        session, error = args.get("session"), args.get("error")
        current = host.studio.agent(agent_id).get("session") or ""
        if isinstance(session, str) and session and current and not session.startswith(current):
            return self._reply(409, {"error": "signal from an earlier session"})
        host.studio.turn_ended(agent_id, ok=bool(args.get("ok", True)),
                               error=error[:200] if isinstance(error, str) and error else None)
        return self._reply(200, {"result": "ok"})

    def _upload(self):
        """File one dropped file, sent as the raw body. The connection closes unless the whole body was read."""
        self.close_connection = True
        if not self._origin_ok():
            return self._reply(403, {"error": "unexpected Origin"})
        if not self._owner_authorized():
            return self._reply(401, {"error": "owner token required"})
        if self.host.refs is None:
            return self._reply(400, {"error": "references need a vault"})
        query = parse_qs(urlsplit(self.path).query)
        try:
            length = int(self.headers.get("Content-Length") or -1)
        except ValueError:
            length = -1
        if length < 0:
            return self._reply(411, {"error": "the file's size is missing"})
        if length > references_mod.MAX_BYTES:
            return self._reply(413, {"error": "files up to 200 MB can be dropped"})
        pick = lambda name: (query.get(name) or [None])[0]
        try:
            record = self.host.refs.file(pick("world"), pick("name") or "", self.rfile, length,
                                         source=pick("source") or "finder", note=pick("note"))
        except references_mod.FilingError as exc:
            return self._reply(400, {"error": str(exc)})
        except OSError as exc:
            return self._reply(500, {"error": "could not save the file: " + str(exc)[:120]})
        self.close_connection = False
        self.host.studio.note("Robin added " + record["name"] + " to " + record["folder"]
                              + (" (already there)" if record.get("duplicate") else ""), world=record["world"])
        return self._reply(200, {"result": record})

    def _origin_ok(self):
        """Whether a change comes from TAKAMA's own page. A request with no Origin is not from a browser."""
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        port = str(self.server.server_address[1])
        return origin in ("http://127.0.0.1:" + port, "http://localhost:" + port)

    def _term(self, action):
        try:
            return self._reply(200, action())
        except (term_mod.TermError, studio_base.Conflict) as exc:
            return self._reply(409, {"error": str(exc)})
        except studio_base.ToolError as exc:
            return self._reply(400, {"error": str(exc)})
        except (KeyError, TypeError, ValueError) as exc:
            return self._reply(400, {"error": "bad arguments: " + type(exc).__name__})
        except Exception as exc:
            return self._reply(502, {"error": str(exc)[:200]})

    def _robin_action(self, name, args):
        try:
            if name == "worlds":
                result = self.host.robin_add_world(args)
            elif name == "main":
                result = self.host.robin_start_main(args)
            elif name == "close":
                result = self.host.robin_close(args)
            elif name == "stop":
                result = self.host.robin_stop_agent(args)
            elif name.startswith("launch_"):
                result = self.host.robin_launch(name, args)
            elif name in OWNER_STUDIO_ACTIONS:
                result = self.host.robin_studio(name, args)
            else:
                result = self.host.robin_act(name, args)
        except (viewer_mod.ViewerError, references_mod.FilingError) as exc:
            return self._reply(400, {"error": str(exc)})
        except studio_base.Conflict as exc:
            return self._reply(409, {"error": str(exc)})
        except studio_base.ToolError as exc:
            return self._reply(400, {"error": str(exc)})
        except (KeyError, TypeError, ValueError) as exc:
            return self._reply(400, {"error": "bad arguments: " + type(exc).__name__})
        return self._reply(200, {"result": result, "state": self.host.robin_state()})

    # -- requests that read ------------------------------------------------------------------------

    def do_GET(self):
        if not self._host_ok():
            return self._reply(403, {"error": "unexpected Host header"})
        if self.path == "/api/health":
            return self._reply(200, {"ok": True, "version": 3})
        if self.path.startswith("/api/agent/notices"):
            agent_id = self._agent()
            if agent_id is None:
                return
            try:
                wait = float(parse_qs(urlsplit(self.path).query).get("wait", ["25"])[0])
            except ValueError:
                wait = 25.0
            return self._reply(200, {"notices": self.host.notices.wait(agent_id, wait)})
        if self.path.startswith("/api/owner/"):
            return self._robin_get()
        return self._serve_static()

    def _robin_get(self):
        if not self._owner_authorized():
            return self._reply(401, {"error": "owner token required"})
        split = urlsplit(self.path)
        parts, query = split.path.strip("/").split("/"), parse_qs(split.query)
        first = lambda name, default=None: query.get(name, [default])[0]
        if parts[2:3] == ["term"] and len(parts) == 5 and parts[4] == "read":
            live = self.host.terms.get(unquote(parts[3]))
            if live is None:
                return self._reply(409, {"error": "this terminal has ended; open it again"})
            try:
                offset, epoch, wait = int(first("from", "0")), first("epoch"), float(first("wait", "20"))
            except ValueError:
                return self._reply(400, {"error": "bad read parameters"})
            return self._reply(200, live.read(offset, epoch=int(epoch) if epoch else None, wait=wait))
        name = parts[2] if len(parts) == 3 else None
        try:
            if name in READS or (name in FILE_READS and self.host.viewer is not None):
                return self._answer((READS.get(name) or FILE_READS[name])(self.host, first))
            if parts[2:3] == ["thread"] and len(parts) == 4:
                return self._answer(owner_api.thread_view(self.host.studio, unquote(parts[3]), first("since")))
        except (studio_base.ToolError, viewer_mod.ViewerError) as exc:
            return self._reply(400, {"error": str(exc)})
        return self._reply(404, {"error": "not found"})

    # -- the page's files --------------------------------------------------------------------------

    def _serve_static(self):
        raw = unquote(urlsplit(self.path).path)
        rel = "space.html" if raw in ("", "/") else raw.lstrip("/")
        segments = rel.split("/")
        if any(seg in ("..", "") for seg in segments) or any(seg.startswith(".") for seg in segments) \
                or os.path.isabs(rel):
            return self._static_error(404)
        ext = Path(rel).suffix.lstrip(".").lower()
        content_type = "image/svg+xml" if rel == "assets/aki.svg" else STATIC_TYPES.get(ext)
        if content_type is None:
            return self._static_error(404)
        full = (UI_DIR / rel).resolve()
        try:
            full.relative_to(UI_DIR.resolve())
        except ValueError:
            return self._static_error(404)
        try:
            data = full.read_bytes()
        except OSError:
            return self._static_error(404)
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self._static_headers(CSP_TERM if rel == "term.html"
                             else page_csp(self.host.viewer.port if self.host.viewer is not None else None))
        self.end_headers()
        self.wfile.write(data)

    def _static_error(self, status):
        body = json.dumps({"error": "not found"}).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self._static_headers()
        self.end_headers()
        self.wfile.write(body)

    def _static_headers(self, csp=CSP):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", csp)


class Http:
    """The part of ``Host`` that opens the port."""

    # -- the two ports -----------------------------------------------------------------------------

    def serve(self, port=PORT):
        """The page's server. Tells the viewer its port, the only page allowed to frame files."""
        server = ThreadingHTTPServer(("127.0.0.1", port), type("Handler", (Requests,), {"host": self}))
        server.daemon_threads = True
        if self.viewer is not None:
            self.viewer.main_port = server.server_address[1]
        return server

    def serve_viewer(self, port=VIEWER_PORT):
        """The viewer's own port, or any free one when it is taken. Starts after ``serve``, to know the page's port."""
        if self.viewer is None:
            return None
        try:
            return self.viewer.serve(port)
        except OSError:
            return self.viewer.serve(0)
