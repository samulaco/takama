# Developer guide

How TAKAMA Aki is put together, how to run it while you change it, and what each file does. The [front page](../README.md) says what it is for, and the [user guide](GUIDE.md) says how each part of the page works.

## Contents

- [Run it](#run-it)
- [Test it](#test-it)
- [How it fits together](#how-it-fits-together)
- [Code map](#code-map): the groups, and the map of every file
- [Documents](#documents)

## Run it

```bash
python3 start.py             # the demo, or your studio after setup
python3 start.py --setup     # set up a real studio
python3 start.py --check     # list what TAKAMA needs and what was found
```

| What | Where |
|---|---|
| Host and page | A port on `127.0.0.1` only. `start.py` prints the link, which carries the owner's key |
| Viewer | The next port. It serves vault files under short-lived keys only the page gets |
| Messages | A local NATS server the host starts for itself, on its own port |
| State | A folder in `~/Library/Application Support`, outside the home folder. Agents cannot read it |
| Settings | `privacy.json` and `charter.json`, read through `core/owner_settings.py` |

A change to a file in `ui/` shows after a page reload. A change to a Python file needs a host restart, and running agents need a new session to load changed tool definitions.

### PDF text editing

Replacing text inside a PDF needs one optional package. Restart the host afterwards.

```bash
python3 -m pip install --target .venv/aki-pdf 'PyMuPDF==1.26.5'
```

## Test it

```bash
python3 -m unittest discover tests
cd ui && node --test test/*.cjs test/*.mjs
```

The tests start no agent, call no AI service and spend nothing. `tests/test_bus_live.py` skips itself without a local `nats-server`.

Thirteen checks in `demo/` drive the page in a real browser. They need `playwright-core` on `NODE_PATH` and its Chromium. Each starts its own demo host.

| Check | Covers |
|---|---|
| `studio-check.cjs` | The whole page: a file drop, PDF markup, undo and a panel an agent made |
| `interaction-check.cjs` | Long conversations, windows and keyboard use |
| `canvas-check.cjs` | The owner and an agent working on one board at once |
| `commons-check.cjs`, `together-check.cjs` | Several agents and the owner on the same work: the Open Studio, positions, agreements, the Overview |
| `group-check.cjs` | Main's Group: what leads each card, answering on it and writing to projects |
| `picture-check.cjs`, `writer-check.cjs` | Editing pictures, Word and Markdown |
| `tools-check.cjs` | Usage and Terminals |
| `main-check.cjs` | Main's screen: its conversation, the projects' activity, files and canvas |
| `slash-check.cjs` | What a slash opens in a conversation, an agent's effort, what is left of its plan, compacting it, starting it fresh, and a request it takes back |
| `ask-check.cjs` | The notice when a terminal waits for a choice |
| `notes-check.cjs` | The owner's notes on pictures, pages, passages and a canvas |

Set `AKI_EVIDENCE` to a folder to keep the screenshots. [The demo kit](../demo/README.md) runs the real host with simulated agents. Use it to check a change on the page.

## How it fits together

The page calls the **owner API** (`/api/owner/*`, the owner's key) on the host (`host.py`). The host
keeps all state in one journal (`core/coordination_store.py`) through the studio core (`studio/studio.py`), and
starts agents (`studio/launch.py`, `agents/providers.py`) inside a grant compiled for each brand (`agents/grants.py`):
what the agent may read and write, never TAKAMA's state or the owner's private folders. Agents talk
back through their own `takama` MCP server (`takama_mcp.py` → `/api/tool/<name>` with their own key)
and hooks (`takama_signal.py`, `takama_step.py`). Messages between agents travel over NATS
(`core/bus.py`, `core/mailroom.py`) and are written to threads, which are Markdown files in each world's
project folder (`core/threads.py`). The page polls `GET /api/owner/state` and the open thread.

**How agents find tools.** Both brands load tools by searching. On Claude, each role starts with its four or five most used tools loaded (`CORE` in `takama_mcp.py`) and a map of the rest in the server's instructions. Codex 0.177 shows only the first 250 characters of those, so there they are a summary and `studio/launch.py` puts the map in the brief. The map names only tools the role may use. A new tool needs a place in `MAP`, which `tests/test_tool_map.py` checks. The host still checks every call.

## Code map

[AGENTS.md](../AGENTS.md) is the short guide for anyone changing this code. [CODE_MAP.md](../CODE_MAP.md) lists every file with what it does, what it uses and what tests it, and where to start for a kind of change. [SCREENS.md](../SCREENS.md) finds the code behind a screen or a button. Both are built from the code, and `tests/test_code_map.py` fails when one is out of date.

Each folder uses only the ones above it in this table, which `tests/test_layers.py` checks.

| Folder | Holds |
|---|---|
| `core/` | The journal on disk, messages, conversations, turns, costs and shared rules |
| `agents/` | Brands, what an agent may read and write, what it is told, delivery |
| `work/` | Projects and their files: takes, viewing, editing, versions, pictures |
| `studio/` | Rooms, reports, Group, starting agents, the ledger |
| `tables/` | The canvas, the Open Studio, the Overview, agreements, Inspiration |
| `resident/` | Hotaru and the Playground |
| `server/` | Routes, keys and the owner's requests |

`ui/` is the page: its shell, Main Group and Worlds, Canvas, and Explore. The scripts at the top are run by path from outside: `host.py`, `start.py`, `doctor.py`, `usage.py`, `takama_mcp.py` and the hooks.

## Documents

| Document | Describes |
|---|---|
| [GUIDE.md](GUIDE.md) | How each part of the page works |
| [OWNER_API.md](../OWNER_API.md) | The API between the page and the host, and the rules the host keeps |
| [ui/README.md](../ui/README.md) | The page: how it loads, the shared scripts, Terminals and its tests |
| [demo/README.md](../demo/README.md) | The demo kit |
| [PRIVACY.md](../PRIVACY.md) | What leaves the Mac, every setting, and what is not protected |
| [DEPENDENCIES.md](../DEPENDENCIES.md) | What the demo and a real studio need |
| [SCALING.md](../SCALING.md) | What limits it, with measurements |

## Descriptions in the code

- A file starts with one sentence that says what it does. The code map is built from it.
- A file over about 250 lines is divided by headers, `# -- name ---` in Python and `// -- name ---` in JavaScript. The map lists them for the longer files.
- A function or class gets a one-line description when its name does not say it all. It names what an editor must keep: a security check, a fixed order, a format another program expects.
- There are no other notes. Reasons and history go in the commit message.
