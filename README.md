# TAKAMA Aki

TAKAMA Aki is a creative studio where one person works with several AI agents on their own Mac. The agents are real command-line sessions: Claude Code and Codex, and Gemini when it is switched on. TAKAMA starts them, limits what each may read and write, carries messages between them, and shows the work in one local page.

Underneath is **TAKAMA OS**: one folder on your Mac that holds all your data as plain files, from projects and decisions to priorities and the rules every agent follows. Setup makes it for you, or works with a folder you already have.

TAKAMA Aki is a research prototype.

![Main: its conversation, and what every project is doing](docs/images/main.jpg)

**[See the presentation](docs/TAKAMA-Aki.pdf)**, eighteen pages. The same pages for a browser are in [docs/presentation.html](docs/presentation.html).

## Contents

- [Run the demo](#run-the-demo): five minutes, no accounts, nothing spent
- [Set up a real studio](#set-up-a-real-studio), and the [install guide](docs/INSTALL.md) step by step
- [TAKAMA OS, the folder underneath](#takama-os-the-folder-underneath): what setup makes, and how a project is kept
- [Which AI providers it works with](#which-ai-providers-it-works-with)
- [What it explores](#what-it-explores): the six ideas behind it
- [The places](#the-places): Home, Main, Worlds, Explore
- [How it is built](#how-it-is-built)
- [Where to read the code](#where-to-read-the-code)
- [Tests](#tests)
- [Limits](#limits)
- [Getting help](#getting-help)
- [License](#license)

## Run the demo

You need Python 3.9 or later and a browser. Nothing is installed and no AI service is called.

```bash
python3 start.py
```

On a Mac you can also double-click **Start TAKAMA.command**. If the Mac refuses it because it was downloaded, use the line above, which does the same. The page opens in your browser. The demo runs the real host and the real page over a throwaway folder with three made-up projects (Night Ferry, Salt Flats, Paper Lanterns). The agents are simulated by small scripts that answer after a moment, so every screen can be tried. Stop it with Ctrl-C.

Things to try:

1. **Main**: write to Main in the middle. The panel beside it lists what waits for you, what is in progress and what is completed in every project. **Files** and **Canvas** are its other tabs.
2. **Main Group**, first in the list at the left: a group chat with Main and every project's lead. Pick an answer under a question, reply to a message with the arrow beside it, or write `@` and a project's name.
3. **Waiting for you**, the tray at the top right: the same questions one at a time, with approvals.
4. **Worlds**: press a planet to see what the project holds, its Overview and its files. **Conversation** opens its lead beside its canvas.
5. **A project's canvas**: drop a file, draw, or leave a note. **+** at the top adds another canvas, and **B** a dated board for a work session. In **Night Ferry**, write "show me two versions" to its lead.
6. **Explore**: the Open Studio and the Playground.

[demo/README.md](demo/README.md) describes the kit in full.

## Set up a real studio

The [install guide](docs/INSTALL.md) goes through it step by step, with what to do when something is missing. In short:

```bash
python3 start.py --setup     # your name, home folder, private folders, what is missing
python3 start.py             # from then on: starts your studio and opens it
python3 start.py --check     # only list what TAKAMA needs and what was found
```

Double-clicking `Install TAKAMA.command` runs the same setup. It does four things:

1. **Your name.** The code calls the owner Robin. Setup asks for your first name, and from then on TAKAMA runs from a copy of the code that says your name on the page and in everything agents are told. The copy is kept in `~/Library/Application Support/TAKAMA Code` and is made again when the code changes.
2. **Your home folder.** It copies the starter in [home/](home) to the place you choose, with your name in it: the two rule files every agent gets, a note about you, a priorities note, the claim board, fifteen personas, two templates and the folders the rules speak of. A file that is already there is never replaced.
3. **Your private folders.** It asks which folders no agent may ever read, says which ones it added and which it cannot, and saves the list where agents cannot open it.
4. **What is missing.** It checks the Mac and offers, one question each, to install `nats-py` into an environment of TAKAMA's own, `nats-server` with Homebrew, and the Claude Code and Codex command lines with npm. Each command is shown before you answer. Signing in to Claude Code and Codex is yours to do.

Setup starts no agent. A studio started this way keeps its own state folder and ports.

You need two things first: [Homebrew](https://brew.sh) for `nats-server`, and [Node.js](https://nodejs.org) for the two command lines, which `brew install node` installs. Setup says so when one is missing or an installer fails, and can be run again.

Agents read and change real files in the folder you choose, so keep a backup of it. Before you start, read what TAKAMA does not protect in PRIVACY.md.

- [PRIVACY.md](PRIVACY.md): what leaves the Mac, every setting, and what is not protected
- [DEPENDENCIES.md](DEPENDENCIES.md): what is needed for the demo, for a real studio, and what is optional
- [SCALING.md](SCALING.md): what limits it, measurements, and what going further would take

## TAKAMA OS, the folder underneath

TAKAMA OS is the folder everything lives in. It stays on your Mac: there is no TAKAMA account, server or cloud copy. What an agent reads does go to the provider whose model runs it, and [PRIVACY.md](PRIVACY.md) lists all of it.

The files are Markdown, pictures and whatever a project needs, so they open in Finder, Obsidian or any editor, and another AI tool can read the same rules.

```text
Your home folder
├── AGENTS.md, SECURITY.md   the rules every agent gets a copy of
├── Operations/              current priorities, who is working where, fifteen personas
├── Projects/                one folder per project
├── Areas/  Sources/         ongoing responsibilities, and raw material
├── Knowledge/  Decisions/   what you have reviewed: agents propose, you approve
├── Skills/  Templates/      ways of working and note shapes, changed the same way
└── Me/  Journal/  Inbox/  Archive/   private: no agent in TAKAMA reads them
```

The starter has the structure, the rules, short personas and two templates. `Skills/` and `Areas/` start empty.

On the page, a project has the same five parts: its Overview, Artifacts, References, Files and Notes.

![A project's artifacts](docs/images/artifacts.jpg)

In the folder, every project is kept the same way:

```text
Projects/Night Ferry/
├── Night Ferry.md           what it is, where it stands, the next action
├── Input/                   references and briefs
├── WIP/                     takes and drafts
├── Final/                   what is done
└── TAKAMA/
    ├── threads/             every conversation, as Markdown
    ├── handoff.md           where the lead left off, for the next session
    └── ledger.json          the work and its state
```

A new project can start as a film, a visual identity, research, a deck, an app or blank. Each kind suggests its folders, a crew and the steps. The folders are made when something goes in them.

## Which AI providers it works with

| Provider | Runs through | Can be | State |
|---|---|---|---|
| Anthropic | Claude Code, on your plan | Main, a lead, a worker, Hotaru | Needed today |
| OpenAI | Codex, on your plan | Main, a lead, a worker, Hotaru | Needed today |
| Google | Antigravity (`agy`), on your plan | A worker | Off until you switch it on in `providers.json` |
| DeepSeek, or another service you set | Hermes, paid by use | Hotaru only | Optional |

One project can mix them. Each agent gets the same rules, project note and handoff, whichever model runs it. An agent that is resting can move to another brand and keep its role, its access and its handoff. The menus show the models that `claude` and `codex` themselves offer on your account, so a new one appears without an update of TAKAMA. Where a model takes effort levels, an Effort menu stands under it. A ring beside the model shows how much is left of that plan's 5-hour limit. Press it to see the week and the other plans too. The numbers are the ones Claude and ChatGPT report themselves, so use outside TAKAMA counts. Type `/` in a conversation for the model, a compact, a fresh start, the agent's terminal and the skills in your `Skills` folder. A compact asks the agent to write its handoff first, then starts it fresh from it. A new provider needs an entry in `providers.json` and an adapter in `agents/providers.py`.

## What it explores

**1. The owner's files are the record.** TAKAMA works over one folder of plain files, the owner's *home*. Every conversation is a Markdown file inside its project's folder. Nothing lives only in a database, and the work stays readable without TAKAMA.

**2. Agents work inside limits the host enforces.** Each agent gets a grant: the folders it may read, the folder it may write, and the tools it may call. Private folders are listed in [privacy.json](privacy.json), and no agent can read them or change the list. Main can move files and put them in the Trash without a card when you ask it to. Private and protected folders are refused, and you can undo either one. Standing rules for what may start without the owner's approval are in [charter.json](charter.json): at most 8 agents at once, 4 in a project, 6 automatic starts an hour. Leads and workers have no way to reach a paid service. Main is told to ask before spending anything, which TAKAMA does not check for the tools your brand's own settings give Main. See `agents/grants.py`, `agents/read_scope.py`, `core/write_scope.py`, `scope_hook.py` and `agents/charter.py`.

**3. One queue for what needs the owner.** With several agents, questions pile up in many conversations. *Waiting for you* gathers them into one queue, one question at a time, each with its project and the picture it is about. *Main Group* is a group chat with every project's lead: questions, results and ideas arrive as messages, and a reply reaches only the project it answers or tags. *Main* lists the same work by its state: waiting, in progress, completed. What one agent asks another is followed too: after 10 minutes without an answer TAKAMA reminds the other agent once, and after 10 more the question joins the queue, where the owner can answer it, have it asked again or let the asker go on. See `ui/main-panel.js`, `ui/group.js`, `server/cards.py`, `ui/waiting.js` and `studio/open_questions.py`.

![Main Group](docs/images/main-group.jpg)

![Waiting for you](docs/images/waiting-for-you.jpg)

**4. Agents can disagree on the work.** On a project's board an agent's comment takes a position: it *adds*, *asks* or *differs*, with a reason. The owner settles a difference with Agree, Keep as is, or Both stand. *Try it* copies the canvas so an idea can be tried beside the first. Short lines about the work can become *Agreed*; agents may suggest or question one, and only the owner makes one stand. An agreement never gives a permission. See `tables/agreements.py`, `work/annotations.py` and `tables/spatial.py`.

![A project's canvas beside the conversation with its lead](docs/images/project.jpg)

**5. Agents answer alone before they see each other.** The Open Studio is one table shared by every project. When the owner invites agents to a piece, *Each answers alone first* hides their answers from one another until all are in, so the answers stay independent. It holds words and one drawing per piece, never files or paths. See `tables/commons.py`.

![Open Studio](docs/images/open-studio.jpg)

**6. A resident agent with no task.** Hotaru lives in the Playground. Nobody assigns him work. He reads what he is allowed to, makes what he wants in his own folder, and can ask the owner one thing at a time. His energy is the real use of the owner's plan, read from the provider, and not a clock or a quota. Nothing about his character or taste is written in code: he gets facts and tools. Four needs (discovery, surprise, range, social) rise only with things that happened and less when he repeats himself. Going back to the same thing on the same day bores him, while coming back to it on other days grows into an interest. While he rests a script sorts his thoughts without calling a model, so he can wake tired, bored, inspired or restless. The page shows his line of thought: each step, its reason, and the words he wrote while working. A keeper copies every version of every file he makes, so the record of how his work changed is complete. See `resident/resident.py`, `agents/resident_home.py`, `resident/resident_self.py`, `resident/resident_mind.py`, `resident/resident_trail.py` and `resident/resident_record.py`.

![The Playground](docs/images/playground.jpg)

## The places

| Place | What it is for |
|---|---|
| Home | The opening page: Main, and what waits for you |
| Main | **Main Group**, a group chat with Main and every project's lead. **Main**, its conversation with the projects' activity, files and its canvas beside it |
| Worlds | Every project as a planet. Inside one: its Overview, its pictures and films, references, files and notes. **Conversation** opens its lead beside a free canvas for files, pictures, PDFs, diagrams and callouts |
| Explore | The Open Studio, the Playground, and Inspiration |

![Worlds](docs/images/worlds.jpg)

## How it is built

```text
 browser page (ui/space.html, plain JavaScript modules, no build step)
        │  owner API over local HTTP, token in the link
        ▼
 host.py ── owner_api.py ── studio.py ── coordination_store.py (one writer, a journal on disk)
        │                      │
        │                      ├── threads: Markdown files in each project folder
        │                      └── grants, charter, privacy lists
        ▼
 launch.py / providers.py ── one command-line session per agent, inside its grant
        ▲
        │  takama_mcp.py: the tools an agent calls (read_space, edit_space, propose_space,
        └── screenshot, commons, agreements, overview, viewpoint, research, ...)
```

- The demo and the tests need only Python's standard library. A real studio also needs a local NATS server and its Python client to carry messages to agents.
- State is kept outside the home folder, in the user's application support folder.
- TAKAMA's own tools go through the host, which checks the agent's grant on every call. The commands and file edits an agent makes itself are held by the Mac's sandbox (Codex, Gemini) or by a check before each edit (Claude).

[OWNER_API.md](OWNER_API.md) lists every request the page can make. [docs/DEVELOPER.md](docs/DEVELOPER.md) says how it fits together and how to test a change. [docs/GUIDE.md](docs/GUIDE.md) says how each part of the page works.

## Where to read the code

[AGENTS.md](AGENTS.md) is the short guide for anyone, person or agent, changing this code. [CODE_MAP.md](CODE_MAP.md) lists every file with what it does, what it uses and what tests it. [SCREENS.md](SCREENS.md) finds the code behind a screen or a button. Both are built from the code, and a test fails when one is out of date.

| If you care about | Start here |
|---|---|
| What an agent may read and write | `agents/grants.py`, `agents/read_scope.py`, `core/write_scope.py` |
| How an agent is started and briefed | `studio/launch.py`, `agents/packets.py`, `agents/providers.py` |
| The tools agents have | `takama_mcp.py` |
| Main's screen | `ui/main-panel.js`, `ui/activity-model.js`, `studio/ledger.py` |
| Main Group | `studio/group.py`, `server/cards.py`, `ui/group.js` |
| Looking things up online | `agents/research.py`, `studio/lookups.py` |
| Positions and agreements | `work/annotations.py`, `tables/agreements.py`, `ui/agreed.js` |
| The shared table | `tables/commons.py`, `ui/commons.js` |
| The resident agent | `resident/`, `ui/hotaru.js` |
| A project's board | `tables/spatial.py`, `ui/work.js`, `ui/board.js` |
| The waiting queue | `ui/waiting-model.js`, `studio/open_questions.py` |

About 74,000 lines: 115 Python modules, most of them in seven layered folders, with 94 test files, and 98 page modules with 43 test files.

## Tests

```bash
python3 -m unittest discover tests          # host: about 1,390 tests, two minutes
cd ui && node --test test/*.cjs test/*.mjs       # page: about 290 tests
```

Thirteen browser checks in `demo/*-check.cjs` drive the demo with Playwright (`playwright-core` on `NODE_PATH`), for example `node demo/studio-check.cjs`.

## Limits

- **macOS only** for real agents, which also need their command-line tools installed and signed in.
- **Gemini is a worker only**, and is off until you switch it on in `providers.json`.
- **Hermes runs Hotaru only**, in a sandbox of its own and paid by use. It is switched off for Main and workers, because its turns there run outside the sandbox.
- **The owner's name is swapped in as text.** Until setup, and in the demo before setup, the owner is called Robin. Internal ids say `robin` (a sender id, a hold reason) and stay that way; nobody sees those on the page.
- **`home/` is the starter for a new home folder.** Its `AGENTS.md` is the contract TAKAMA is built on: the folders, who may write where, the claim board and the memory rules. `CLAUDE.md` points Claude Code at it. `SECURITY.md` holds the safety rules every agent gets. The other notes and the personas are short starters. Setup copies them into the folder you choose and never replaces a file that is there.
- Some modules connect to tools that are not in this repository (`work/koma_kit.py`, `work/kibun_look.py`, `agents/hermes_*.py`) and do nothing without them.

## Getting help

1. [If something is wrong](docs/INSTALL.md#if-something-is-wrong) in the install guide has the usual messages and what to do about them.
2. `python3 start.py --check` lists what TAKAMA needs, what it found on your Mac and how to get what is missing.
3. Still stuck? Look through the [issues](https://github.com/samulaco/takama/issues), and [report the problem](https://github.com/samulaco/takama/issues/new/choose) if it is not there. Issues are public, so leave out names, keys and private files.

Report a security problem privately: [SECURITY.md](.github/SECURITY.md) says how.

Replies may take a while.

## License

[Apache-2.0](LICENSE). xterm.js is included unchanged under its MIT license; see [NOTICE](NOTICE).
