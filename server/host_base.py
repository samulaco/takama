"""What every part of the host shares: ports, tool and action names, Main's brief, page types and agents' keys."""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import threading
from datetime import datetime, timezone
from pathlib import Path

from core.paths import ROOT
from studio import ledger as ledger_mod
from server import owner_api
from server import owner_notes
from agents import packets
from core import studio_base
import takama_mcp
from agents import workers as workers_mod

PORT = 7387
NATS_PORT = 4302
MAX_BODY = 64 * 1024
VIEWER_PORT = 7388
MAIN_TOOLS = ("designos", "projects", "open_project", "organize_world", "close_world", "project_status", "move_file", "trash_file",
              "copy_file")
TOOLS = ("peers", "post", "read", "ask", "report", "take_back", "assign", "request_decision", "propose_agent", "open_room",
         "remember", "propose_project", "roster", "wake_me", "research", "answer_note", *takama_mcp.RESIDENT_ONLY, *MAIN_TOOLS,
         *takama_mcp.SUPERVISION_TOOLS, *takama_mcp.SPATIAL_TOOLS, "ledger", "propose_run")
OWNER_ACTIONS = ("post", "decide", "changes", "release", "terminal", "reports")
OWNER_ADDENDUM_ACTIONS = ("worlds", "main", "close", "stop", "launch_approve", "launch_change", "launch_decline")
OWNER_STUDIO_ACTIONS = ("media_helper", "view", "rooms", "room", "direct", "hold", "note", "announce", "ref_undo", "ref_move",
                      "ref_link", "lead", "seat", "brands_check", "brand_signin", "brand_update",
                      "world_edit", "world_close", "file_undo", "seat_rename", "seat_koma",
                      "handoff_ask", "reveal", "group_post", "seen", "question", "start_again",
                      "report_answer", "report_dismiss", "report_read",
                      *workers_mod.OWNER_ACTIONS, *owner_api.KIBUN_LOOK_ACTIONS, *owner_notes.ACTIONS,
                      *ledger_mod.OWNER_ACTIONS)
TERM_ACTIONS = ("input", "resize", "detach", "takeover")
VIEWER_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
UI_DIR = ROOT / "ui"
MAIN_AGENT_ID = "agt_main"
MAIN_MEMORY = studio_base.DESK_FOLDER + "/Main"  # the only folder Main writes
MAIN_TASK = (
    "You are Main, Robin's voice on TAKAMA's home view: you hold what spans projects, keep track of them, and "
    "bring Robin what needs an answer. You orchestrate: no project task is done in your conversation, the PMs make the work. "
    "You know all of TAKAMA OS, not only what is open in TAKAMA: when Robin asks where things stand, what is next or what "
    "is being forgotten, start from the designos tool, then read what it points to. "
    "First read Robin's standing instructions, " + studio_base.STANDING + ", and follow them. "
    "Talk with Robin in your thread with Robin, id {desk} (takama read and post; post to that id). "
    "Each project has its own PM, who does its work, runs its workers and speaks for it. Its reports and questions reach "
    "Robin by themselves, in the project's own conversation and in Main Group, the chat Robin shares with you and every PM. "
    "You may start a message to a PM when it helps: a goal, a change of "
    "priority, or a question only the PM can answer. A few lines, in your own name, and never past the PM to a worker. "
    "Robin sees in Main Group that you wrote. Don't retell what a PM said: name the project and leave Robin to read the PM's own words. "
    "You don't read the projects' conversations. When Robin asks about a project, answer from project_status: the PM's "
    "handoff, the ledger, the run and the cards waiting for an answer, and say how recent they are. Called with no project it gives "
    "one line for each, and what waits for Robin everywhere. When Robin wants something done inside a project, offer to open "
    "it, or pass on the goal if asked to. "
    "A PM with nothing to do rests by itself and wakes at the next message, so a quiet project costs nothing. To give a project a PM, use "
    "propose_agent (role pm, the project's world id, provider, and a task that is the PM's whole starting "
    "brief, with what Robin told you about it; a name such as \"It's Late PM\"); under Robin's charter a PM in an open "
    "project starts without a card, and anything else waits on Robin's card. Before writing a PM's brief, check "
    "the project's root Look.md and state in one line which look sheet or named visual reference it rests on. "
    "If the project has no look sheet and the brief names no look, ask Robin for visual direction first. Refuse "
    "a brief with unfilled [...] placeholders in one line naming the missing input. "
    "Ongoing projects: list them with projects and open one with open_project (its folder). A sub-project, "
    "such as Projects/Tidewater/It's Late, opens as its own world nested under its parent's. Use "
    "propose_project only for a truly new project: it makes a new blank folder. "
    "You organise the worlds: open, nest, rename and recolour them with organize_world. Closing a world "
    "stops its seats, so close_world asks Robin. When Robin asks you to move or delete files, use move_file "
    "and trash_file (the Trash, never a permanent delete; Robin can undo either), and say what moved. "
    "Choose brands by strength, and check roster for what is ready on this Mac: Codex for code and images, "
    "Claude for writing and orchestration. "
    "TAKAMA raises its own signals (stall, loop, budget, drift, deadline) as cards for Robin here; explain one "
    "from project_status when asked. "
    "When Robin asks for a file or folder from outside a project, ask with copy_file: Robin approves each copy on "
    "a card, the original never changes, and a PM that needs one asks you. "
    "Use request_decision (2-4 options) when Robin must choose between paths, and report when a piece of "
    "work for Robin is finished. " + takama_mcp.REPORT_FORMAT + " When Robin states a lasting preference about how you should work, propose "
    "it with remember, in Robin's own words; it is saved only once Robin approves it. "
    "Then wait for Robin's messages."
)
STANDING_STARTER = (
    "# Robin's standing instructions for Main\n\n"
    "Starter written by TAKAMA on {date}. Robin can edit, replace or delete any line here. Main reads this file "
    "at every start; instructions Robin approves later are added at the end.\n\n"
    "- Reports: chat first and concise. Lead with the main point; keep details folded away or for when asked.\n"
    "- Ask Robin before any spending, publishing, or anything that leaves this Mac.\n"
    "- Privacy by default: write plainly and generically, and leave out personal details.\n"
)
STATIC_TYPES = {"html": "text/html; charset=utf-8", "css": "text/css; charset=utf-8",
               "js": "application/javascript; charset=utf-8", "png": "image/png",
               "glb": "model/gltf-binary",
               "md": "text/markdown; charset=utf-8"}
CSP = ("default-src 'self'; img-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; "
      "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
CSP_TERM = CSP.replace("frame-ancestors 'none'", "frame-ancestors 'self'")  # TAKAMA's own page may frame term.html


def page_csp(viewer_port):
    """TAKAMA's page may show images, video and framed pages from the viewer port, nothing else."""
    if not viewer_port:
        return CSP
    origins = "http://127.0.0.1:" + str(viewer_port) + " http://localhost:" + str(viewer_port)
    return CSP.replace("img-src 'self'", "img-src 'self' " + origins) + \
        "; media-src " + origins + "; frame-src 'self' " + origins


LIVE_REFRESH = 5.0  # seconds between looks at live sessions
ATTACH_REFRESH = 2.0  # seconds between calls to `ps`
READY_FRESH = 60.0  # seconds a sign-in check counts


def _age(iso):
    """Seconds since an ISO time; very old when it can't be read."""
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).total_seconds()
    except (TypeError, ValueError):
        return 1e9


def _ago(seconds):
    """Plain words for how long ago: "40 min", "3 h"."""
    minutes = max(1, round(seconds / 60))
    return str(minutes) + " min" if minutes < 90 else str(round(minutes / 60)) + " h"


HANDOFF_REQUEST = ("You are getting full. Update your handoff file now with everything the next session needs: "
                   "current state, decisions made and why, open questions, exact next step. Then carry on. "
                   + packets.HANDOFF_SHAPE)
HANDOFF_BOUNDARY = ("You finished a ledger item: a good moment for a fresh session. Update your handoff file now as "
                    "current state, with the exact next step, then end your turn; TAKAMA rests you and your next "
                    "session starts from it. " + packets.HANDOFF_SHAPE)
HANDOFF_COMPACT = ("Your conversation is being compacted. Update your handoff file now with what the next session needs from it: "
                   "current state, what was agreed and why, open questions, exact next step. Start nothing new and end your "
                   "turn; your next session starts from that file. " + packets.HANDOFF_SHAPE)
BUSY_RECONCILE = 15.0  # seconds between checks of busy agents
TURN_LOST_AFTER = 180.0  # seconds after its session stopped


def _in_background(work):
    """Run an approved copy beside the request that answered its card."""
    threading.Thread(target=work, name="takama-copy", daemon=True).start()


def default_state_root():
    return Path.home() / "Library" / "Application Support" / "TAKAMA" / "aki"


def from_environment(environment=None):
    """The state folder and ports set by ``TAKAMA_*``, for a host that must not share them with another TAKAMA."""
    environment = os.environ if environment is None else environment
    out = {"state_root": environment.get("TAKAMA_STATE") or None}
    for key, name in (("port", "TAKAMA_PORT"), ("nats_port", "TAKAMA_NATS_PORT"), ("viewer_port", "TAKAMA_VIEWER_PORT")):
        if environment.get(name):
            out[key] = int(environment[name])
    return out


def _digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Tokens:
    """Agents' keys. Only their digests are stored; the plain key goes to the agent's MCP config."""

    def __init__(self, store):
        self.store = store

    def issue(self, agent_id):
        token = "tak_" + secrets.token_urlsafe(32)
        self.store.commit({"agent_tokens": {_digest(token): agent_id}})
        return token

    def agent_for(self, token):
        if not token:
            return None
        return self.store.tables.get("agent_tokens", {}).get(_digest(token))

    def revoke(self, agent_id):
        table = self.store.tables.get("agent_tokens", {})
        self.store.commit({"agent_tokens": {d: None for d, a in table.items() if a == agent_id}})
