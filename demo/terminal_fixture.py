"""Start the disposable demo with real, harmless terminals.

Each seat's terminal is a small shell in a temporary folder: a banner, 200 numbered lines, then /bin/sh -i.
A Codex seat, "Scout", joins the first project: its terminal keeps running after its viewer leaves.
In a terminal, `. ./ask <words>` shows a menu that waits for a choice, as a brand's own update does.
"""
import tempfile
from pathlib import Path

import demo_host

SCRIPT = ("echo TAKAMA-TEST-TERMINAL pid=$$; i=1; while [ $i -le 200 ]; do echo line $i; i=$((i+1)); done; "
          "echo ready; exec /bin/sh -i")
WORK = Path(tempfile.mkdtemp(prefix="takama-term-"))
ASK = ("clear; printf '%s\\n\\n> 1. Update now\\n  2. Skip\\n\\n  enter continue\\n' \"$*\"; read x; clear; echo took-$x\n")


def interactive_argv(self, session, *, cwd, flags=()):
    return ["/bin/sh", "-c", SCRIPT]


if __name__ == "__main__":
    (WORK / "ask").write_text(ASK, encoding="utf-8")
    demo_host.DemoAgents.interactive_argv = interactive_argv
    plain_register = demo_host.studio_mod.Studio.register

    def register(self, agent_id, **kw):
        if kw.get("cwd") is None:
            kw["cwd"] = str(WORK)
        return plain_register(self, agent_id, **kw)

    demo_host.studio_mod.Studio.register = register
    plain_seed = demo_host.seed

    def seed(s, world, folder):
        plain_seed(s, world, folder)
        if world == "night-ferry":
            pm = demo_host.CREW[world][0]
            s.register("agt_scout", name="Scout", role="worker", world=world, provider="codex", session="scout", parent=pm)

    demo_host.seed = seed
    demo_host.main()
