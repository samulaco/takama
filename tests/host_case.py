"""The host that tests share, over fake brand adapters and in temporary folders. It has no tests of its own.

`HostCase` is a whole host to change through its hooks. A test that builds another host takes `AnyHost`, `fake_mailroom`
and `RecordingProvider`. `only_own_tests` is for a class that borrows the set-up of a class with tests.
"""
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

import host as host_mod
from agents import delivery
from agents import providers
from core import mailroom
from core import threads
from core.coordination_store import CoordinationStore
from core.transport_fake import FakeTransport
from core.turns import TurnReceipts
from studio import launch
from studio import studio as studio_mod


def only_own_tests(cls):
    """A class decorator that leaves out inherited tests: those run in their own file."""
    for name in dir(cls):
        if name.startswith("test_") and name not in cls.__dict__:
            setattr(cls, name, None)
    return cls


# -- the fakes -------------------------------------------------------------------------------------

async def _ready(transport):
    return transport


def fake_mailroom(transport=None):
    """A mailroom over `transport`, or over a new in-memory one."""
    return mailroom.Mailroom(lambda: _ready(FakeTransport() if transport is None else transport))


class RecordingProvider(providers.Provider):
    """Stands in for ClaudeCLI/CodexCLI: records the launch spec, returns a fixed session id."""
    name = "rec"

    def __init__(self, session_id="sess-1", fail=False, delay=0.0):
        self.specs = []
        self.session_id = session_id
        self.fail = fail
        self.delay = delay

    def start(self, spec):
        self.specs.append(spec)
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise providers.ProviderError("boom")
        return self.session_id

    def attach_command(self, session):
        return ["/usr/bin/true", "--session", session]

    def stop(self, session):
        if getattr(self, "stop_fail", False):
            raise providers.ProviderError("stop refused")
        self.stopped = getattr(self, "stopped", []) + [session]


# -- the hosts -------------------------------------------------------------------------------------

class AnyHost(unittest.TestCase):
    """Closes the `host`, `mail`, `store` and `tmp` that a subclass makes in setUp."""
    server = None

    def serve(self):
        """Answer requests at `self.url`, on a free port."""
        self.server = self.host.serve(port=0)
        self.url = "http://127.0.0.1:" + str(self.server.server_address[1])
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def use_work_root(self, folder):
        """Claude seats work in `folder` until the test ends."""
        self.addCleanup(setattr, launch, "CLAUDE_WORK_ROOT", launch.CLAUDE_WORK_ROOT)
        launch.CLAUDE_WORK_ROOT = folder

    def tearDown(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        self.host.close()
        self.mail.close()
        self.store.close()
        self.tmp.cleanup()

    def settle(self, predicate, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(0.02)
        return predicate()

    def activity(self):
        return [a["text"] for a in self.store.tables.get("activity", {}).values()]


class HostCase(AnyHost):
    """Main at the desk and a portfolio project, over a fake Codex. No server until `serve`.

    To change it, set `projects` or extend `make_vault`, `make_adapters` or `add_seats`: they run before the host starts.
    """
    projects = ("Portfolio",)
    real_path = False  # True: no link in the vault's path

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(os.path.realpath(self.tmp.name) if self.real_path else self.tmp.name)
        self.vault = self.root / "vault"
        self.make_vault()
        self.use_work_root(self.root / "work")
        self.store = CoordinationStore(self.root / "state")
        self.mail = fake_mailroom()
        adapters = self.make_adapters()
        deliverer = delivery.Deliverer(dict(adapters), None, TurnReceipts(self.store))
        self.studio = studio_mod.Studio(self.store, threads.ThreadBook(self.store), self.mail, deliverer, vault=self.vault)
        self.studio.kit_roots = {"codex": self.root / "kits-codex", "gemini": self.root / "kits-gemini"}
        for name in self.projects:
            self.studio.add_world(name.lower(), self.vault / "Projects" / name, name=name)
        self.studio.add_world("desk", self.vault / "Operations" / "TAKAMA Desk", name="Desk")
        self.add_seats()
        self.host = host_mod.Host(self.studio, host_mod.Tokens(self.store), adapters=adapters, vault=self.vault,
                                  state_root=self.root / "state-root", url="http://127.0.0.1:1")

    def make_vault(self):
        for folder in ("Operations/TAKAMA Desk", *("Projects/" + name for name in self.projects)):
            (self.vault / folder).mkdir(parents=True)

    def make_adapters(self):
        self.codex = RecordingProvider("sess-pm")
        self.codex.synchronous = True
        return {"codex": self.codex}

    def add_seats(self):
        desk = self.studio.book.open("desk", self.vault / "Operations" / "TAKAMA Desk", "Main", ["agt_main", studio_mod.ROBIN])
        self.studio.set_desk(desk["id"])
        self.studio.register("agt_main", name="Main", role="main", world="desk", provider="codex", session="m")

    def tearDown(self):
        """Wait for what still writes to the store: launches, wakes, and what follows a turn."""
        self.settle(lambda: not self.host._waking and all(
            r["status"] != "launching" for r in self.store.tables.get("launches", {}).values()))
        self.settle(lambda: "takama-after-turn" not in {t.name for t in threading.enumerate()})
        super().tearDown()

    def propose_pm(self, **over):
        args = {"role": "pm", "name": "Portfolio PM", "world": "portfolio", "provider": "codex",
                "task": "Draft the hero section."}
        args.update(over)
        return self.host.call_tool("agt_main", "propose_agent", args)

    def started_pm(self):
        result = self.propose_pm()
        agent_id = self.host.launches.get(result["request"])["agent"]
        self.settle(lambda: self.host.launches.get(result["request"])["status"] == "launched")
        return agent_id
