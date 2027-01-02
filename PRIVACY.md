# Privacy

What TAKAMA protects, every setting that changes it, and what it does not protect.

## In one paragraph

TAKAMA runs on one Mac and serves its page to that Mac only. It sends nothing anywhere by itself and has no telemetry. The agents are command-line programs from Anthropic, OpenAI and Google, and for the resident agent also Hermes with DeepSeek if the owner chooses it, running under the owner's own accounts: whatever an agent reads is sent to the company whose model runs it. So the main privacy control is what each agent is able to read, and TAKAMA enforces that outside the agent, with the Mac's sandbox and the provider's own permission rules.

## What leaves the Mac

| What | Where it goes | When |
|---|---|---|
| Files and messages an agent reads, and what it writes back | The agent's provider (Anthropic, OpenAI or Google), under the owner's account and that provider's terms | Whenever that agent takes a turn |
| The resident's own folder, the owner's messages to it, and what it writes back | DeepSeek, under the owner's API key. Its policy lets it keep what it receives in China and train on it unless the account opts out | Only when the owner chooses *Hermes for Hotaru* as its provider, up to the daily amount set there |
| One short question in general words | The web, through a helper that has no files | Only when the resident, a PM or a worker uses `research`. PMs and workers have a "May look things up online" switch each |
| A plan-usage reading | Codex's own program asks its service how much of the plan is used. Claude Code reports the same after each reply, with no extra request | Every few minutes while the host runs; no project content is in it |
| Paid image or video generation | The generation service | Only through a tool the owner connected to Main's brand. Main is told to ask first; TAKAMA does not enforce it |

Nothing else. TAKAMA's own code makes no outside request: its network calls go to `127.0.0.1`. It does ask the installed `claude` and `codex` which models they offer, with no message and no file; `codex` gets its list from OpenAI. There are two exceptions, both for DeepSeek and both off until the owner uses them: the Playground's Hermes explorer reads the account's balance, and `takama_forward.py` passes on what a resident on Hermes asks its model.

## The settings

**Private folders: `privacy.json`.** Four lists of paths, relative to the home folder.

| List | Meaning |
|---|---|
| `private` | No agent reads these, whatever its role and whatever it is asked. |
| `shared` | Every project's agents may read these besides their own project. |
| `taste` | The resident agent may read these besides the open projects. Empty until you add some. |
| `rules` | The rule files every agent gets a copy of when it starts. |

`python3 start.py --setup` asks for your own private folders and writes the file to `~/Library/Application Support/TAKAMA/studio-settings/`. That folder is closed to every agent, and TAKAMA refuses to start if the settings folder is inside the home folder, since an agent could then widen its own access. It also refuses to start when that file is gone, because the shipped list would open the folders you closed. Setup only adds to the private list, also when you run it again, and refuses a folder outside the home folder instead of leaving it out unsaid. To take a folder off, edit the file yourself; running setup again puts back the ones TAKAMA ships with. After a change, stop TAKAMA and start it again: agents are then rebuilt under the new lists.

**Who reads what, by role.**

| Role | Reads | Writes |
|---|---|---|
| Main | The home folder apart from the private list | Its own folder, `Operations/TAKAMA Desk/Main`. It can also move files and put them in the Trash elsewhere, as below |
| PM | Its own project and the shared folders | Its own project |
| Worker | Its own project and the shared folders | Its own project folder |
| Resident | Its own folder, the taste folders, open projects | Its own folder only |
| Resident on Hermes | Its own folder only | Its own folder only |

Conversation files are written by the host only, so no agent can change what the owner or another agent said. The rule files, and any folder named in `core/write_scope.py` as protected, change only through a proposal the owner approves.

**What Main can change outside its folder.** Main is told to move or trash a file only when the owner asks, and does it with no approval card. TAKAMA refuses protected and private folders, conversations and an open project's folder, puts nothing past the Trash, and offers Undo for both. A copy into a project always waits for a card.

**How the limits are enforced.** Not by asking the agent. Codex runs inside the Mac's sandbox with the network off for its commands: the owner's whole user folder and the shared temp folders are closed, the folders its role may read are opened again, and the private folders are denied last. Of the rest of the user folder it can read only the programs it runs (Codex itself, node, ffmpeg) and the instructions that ship with Codex. Codex skills the owner added, and tools installed in the user folder with pyenv or nvm, are closed to it; ways of working for agents belong in `Skills/`. Claude Code gets deny rules for every private path, and a hook checks each path it tries to edit against real paths, with links resolved. If that check cannot run, the edit is refused. Claude Code is told not to include the git status, which could name private files. The resident agent also has an edit rule on every folder it only reads and a fixed list of tools; on Codex it cannot read the home folder. On Hermes the program, its gateway and the resident's tools share one sandbox that opens the resident's folder and closes the home folder, other disks and every other computer; the API key stays outside it in `takama_forward.py`, which also takes the home folder's path out of each request. TAKAMA leaves the owner's other files out of all it tells a resident there; what the owner writes to it, and what its folder already says, goes as it is. Gemini runs in the same sandbox as a worker only. Every call to one of TAKAMA's own tools goes through the host, which checks that agent's grant again; commands and file edits an agent makes itself are held by the sandbox or the edit check above. See `agents/grants.py`, `agents/read_scope.py`, `core/write_scope.py`, `scope_hook.py` and `studio/launch.py`.

**The resident agent's words.** Its provider's program keeps a log of each session on this Mac. TAKAMA reads the resident's own log, and no other agent's, for the words it wrote while working, and shows them to the owner under Line of thought. No other agent can read them there, and they are kept in TAKAMA's own store.

**What may start without asking: `charter.json`.** At most 8 agents at once, 4 in one project, 6 automatic starts an hour. Three kinds of start need no approval card: a PM in an open project, a worker under its PM, and a new project from a template. Everything else waits for the owner. Leads and workers have no tool that reaches a paid service, and a brand paid by use starts only on a card. Main is told to ask before any spending; TAKAMA does not check that for tools the owner connected to Main's brand. Edit the copy in the settings folder to change the numbers or to empty `no_card`, which makes every start ask.

**Switches on the page, all off at first.**

- *May look things up online*, for each PM and worker. What it asked, and what came back, is listed under the switch.
- *The Open Studio*, the table shared by all projects. It is closed until the owner opens it. It holds words and one drawing per piece, never files or paths, so nothing from one project's folder reaches another project through it.
- *Each answers alone first*, on an invitation, hides agents' answers from one another until all are in.
- *Save it*, on something an agent wants to remember: nothing enters an agent's lasting memory without the owner's press.

**Web questions and connections.** The resident, PMs and workers read the owner's work and have no web tools. On Codex the apps, plugins and tool servers in the owner's own Codex settings are switched off for them too, because those run outside the sandbox; Claude refuses them the same way. `research` passes one question to a separate helper that has the web and no files, no shell and no memory. The question is checked first: no paths, file names, addresses or long numbers, and no name of a project, agent or the owner. A guess the resident adds with `expect` stays on the Mac. Main keeps the web and the connections its brand's settings give it.

**The page.** It answers on `127.0.0.1` only. A request needs the owner's key, which travels in the link's fragment and is never sent to a server by a browser. Requests with an unexpected `Host` or `Origin` are refused, which blocks other web pages from calling it. Files an agent made are shown in a sandboxed frame on a second port. While the owner may write notes on a web page, TAKAMA adds one small script to that frame; it reports the scroll position and the words at a clicked place to TAKAMA's page and to nothing else. The screenshot tool opens only local pages and never TAKAMA's own.

**Where things are kept.**

| What | Where |
|---|---|
| Conversations | Markdown files in each project's `TAKAMA/threads/` folder |
| What agents make | The project folder |
| State, keys, agents' working folders, settings | `~/Library/Application Support/TAKAMA/`, readable by the owner's account only, closed to agents |

**Environment settings.** `TAKAMA_HOME` (the home folder), `TAKAMA_SETTINGS` (the folder with your `privacy.json` and `charter.json`), `TAKAMA_STATE` (state), `TAKAMA_PORT`, `TAKAMA_VIEWER_PORT`, `TAKAMA_NATS_PORT`. `start.py` sets them all.

## What it does not protect

- **The provider sees what its agent reads.** Retention and training use follow the owner's plan with that provider. Keep anything that must not reach a provider in a private folder.
- **Conversations are plain files in project folders.** A sync service or backup that covers the home folder carries them too.
- **Nothing is encrypted by TAKAMA.** It relies on the Mac's own disk encryption and account.
- **Prompt injection is limited, not removed.** An agent that reads a hostile file can be misled inside what it is allowed to do. The limits above bound the damage: it cannot read private folders and cannot write outside what its role may write, and a lead or a worker cannot reach the network except by a `research` question. Main can use the web and the connections of its brand.
- **New settings files made by Codex.** Claude agents are refused a file such as `.git`, `.claude`, `.mcp.json` or `.env` anywhere. Codex agents cannot change one that is already there, but can make a new one inside their own project. Another program that opens the project may then run what it says, so look before you trust a project's settings in another tool.
- **Files outside your user folder, for Codex.** A Codex agent can still read the system, installed programs and other disks, such as an external drive. Keep private files in your user folder.
- **One owner.** There are no accounts or roles for other people. Anyone who can use the owner's Mac account can open the studio.
- **Only macOS.** The sandbox used here does not exist on other systems, so real agents are not offered there.
